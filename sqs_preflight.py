"""Read-only, fail-closed SES/SNS/SQS consumer infrastructure preflight.

The queue must be region- and account-bound, SSE-KMS encrypted, protected
against untrusted SNS publishers, and configured with a dead-letter queue.
Running this module does not create or modify AWS resources.
"""
import json
import re
from urllib.parse import urlsplit

from sns_verification import _TOPIC


def validate_queue_url(queue_url, topic_arn):
    match=_TOPIC.fullmatch(topic_arn or "")
    if not match:
        raise ValueError("Exact SNS topic ARN required")
    suffix=".amazonaws.com.cn" if match.group(1)=="-cn" else ".amazonaws.com"
    region,account=match.group(2),topic_arn.split(":")[4]
    expected_host="sqs."+region+suffix
    try:
        url=urlsplit(queue_url)
        good=(url.scheme=="https" and url.hostname==expected_host
              and url.port in (None,443) and not url.username and not url.password
              and not url.query and not url.fragment
              and re.fullmatch("/"+account+r"/[a-zA-Z0-9_-]{1,80}",url.path or "") is not None)
    except (ValueError,TypeError):
        good=False
    if not good:
        raise ValueError("SQS queue URL must belong to exact SNS region and AWS account")
    return True


def _value_matches(value, expected):
    return value==expected or isinstance(value,list) and expected in value


def _publisher_policy(policy, queue_arn, topic_arn):
    """Reject unrestricted queue writers even when a safe SNS allow also exists.

    All Allow statements granting SendMessage on this specific queue must be
    limited to the exact trusted SNS service and SourceArn; a separately
    permissive wildcard statement makes the entire queue policy unsafe.
    """
    try:
        parsed=json.loads(policy)
        statements=parsed["Statement"]
    except (ValueError,TypeError,KeyError) as exc:
        raise ValueError("Missing valid SQS publisher resource policy") from exc
    if isinstance(statements,dict):
        statements=[statements]
    if not isinstance(statements,list) or not statements:
        raise ValueError("SQS resource policy statements are required")
    trusted=False
    for stmt in statements:
        if not isinstance(stmt,dict):
            raise ValueError("Invalid SQS policy statement")
        if stmt.get("Effect")!="Allow":
            continue
        action=stmt.get("Action")
        actions=[action] if isinstance(action,str) else action
        resource=stmt.get("Resource")
        resources=[resource] if isinstance(resource,str) else resource
        if not isinstance(actions,list) or not isinstance(resources,list):
            raise ValueError("Malformed SQS policy Allow statement")
        # Any wildcard action or resource could grant SendMessage to this
        # queue, so fail closed even if a separate restricted allow exists.
        if any(not isinstance(a,str) for a in actions+resources):
            raise ValueError("Malformed SQS policy permissions")
        if "*" in resources or any("*" in r or "?" in r for r in resources):
            raise ValueError("Wildcard SQS policy resource is not allowed")
        sends=any(a.lower() in ("sqs:sendmessage","sqs:*","*")
                  or "*" in a or "?" in a for a in actions)
        if not sends or queue_arn not in resources:
            continue
        principal=stmt.get("Principal")
        service=principal.get("Service") if isinstance(principal,dict) else None
        condition=stmt.get("Condition")
        exact=condition.get("ArnEquals") if isinstance(condition,dict) else None
        account=topic_arn.split(":")[4]
        extra=condition.get("StringEquals") if isinstance(condition,dict) else None
        additional_ok=(extra is None or extra=={"aws:SourceAccount":account})
        if (service!="sns.amazonaws.com"
                or actions!=["sqs:SendMessage"]
                or resources!=[queue_arn]
                or not isinstance(exact,dict)
                or exact!={"aws:SourceArn":topic_arn}
                or set(condition)-{"ArnEquals","StringEquals"}
                or not additional_ok):
            raise ValueError("SQS sender permission must be restricted to the exact SNS topic")
        trusted=True
    if not trusted:
        raise ValueError("SQS trusted SNS sender permission missing")
    return True

def check_queue(client, queue_url, topic_arn):
    validate_queue_url(queue_url,topic_arn)
    attrs=client.get_queue_attributes(QueueUrl=queue_url,
        AttributeNames=["QueueArn","RedrivePolicy","KmsMasterKeyId","Policy"])["Attributes"]
    arn=attrs.get("QueueArn")
    parts=arn.split(":") if isinstance(arn,str) else []
    if (len(parts)!=6 or parts[0:3]!=["arn", "aws", "sqs"]
            and parts[0:3]!=["arn","aws-us-gov","sqs"]
            and parts[0:3]!=["arn","aws-cn","sqs"]):
        raise ValueError("Invalid SQS QueueArn")
    topic=topic_arn.split(":")
    if len(parts)!=6 or parts[1]!=topic[1] or parts[3]!=topic[3] or parts[4]!=topic[4]:
        raise ValueError("SQS queue partition, account or region does not match SNS topic")
    if not attrs.get("KmsMasterKeyId"):
        raise ValueError("SQS SSE-KMS encryption is required")
    try:
        redrive=json.loads(attrs.get("RedrivePolicy",""))
        dead=redrive["deadLetterTargetArn"]
        receives=int(redrive["maxReceiveCount"])
    except (ValueError,TypeError,KeyError) as exc:
        raise ValueError("SQS dead-letter queue redrive policy required") from exc
    if not 3<=receives<=10 or not isinstance(dead,str) or not dead.startswith(":".join(parts[:5])+":") or dead==arn:
        raise ValueError("Invalid SQS dead-letter queue target or max receive count")
    _publisher_policy(attrs.get("Policy"),arn,topic_arn)

    # A RedrivePolicy can refer to a DLQ that no longer exists, has no
    # encryption or deletes undelivered messages too soon. Inspect the actual
    # target before polling; never silently assume the ARN is usable.
    dead_name=dead.split(":")[-1]
    dead_url=client.get_queue_url(
        QueueName=dead_name,QueueOwnerAWSAccountId=parts[4])["QueueUrl"]
    validate_queue_url(dead_url,topic_arn)
    dead_attrs=client.get_queue_attributes(QueueUrl=dead_url,
        AttributeNames=["QueueArn","KmsMasterKeyId","MessageRetentionPeriod"])["Attributes"]
    if dead_attrs.get("QueueArn")!=dead:
        raise ValueError("Dead-letter queue ARN mismatch")
    if not dead_attrs.get("KmsMasterKeyId"):
        raise ValueError("Dead-letter queue must also use SSE-KMS")
    try:
        retention=int(dead_attrs.get("MessageRetentionPeriod",""))
    except (ValueError,TypeError) as exc:
        raise ValueError("Dead-letter retention period missing") from exc
    if not 345600<=retention<=1209600:
        raise ValueError("Dead-letter retention must be 4–14 days")
    return {"kms_encrypted":True,"dead_letter_queue_configured":True,
            "dead_letter_queue_verified":True,
            "publisher_restricted_to_topic":True}


def main():
    import os
    import boto3
    from botocore.config import Config
    queue=os.environ["SES_EVENT_QUEUE_URL"]
    topic=os.environ["SES_EVENT_SNS_TOPIC_ARN"]
    region=os.environ["AWS_REGION"]
    validate_queue_url(queue,topic)
    if topic.split(":")[3]!=region:
        raise SystemExit("SNS topic region does not match AWS_REGION")
    client=boto3.client("sqs",region_name=region,
        config=Config(connect_timeout=5,read_timeout=10,retries={"total_max_attempts":1}))
    check_queue(client,queue,topic)
    print("SQS SNS publisher, encryption and dead-letter queue checks passed.")


if __name__=="__main__":
    main()
