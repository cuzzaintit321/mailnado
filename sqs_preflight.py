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
    try:
        parsed=json.loads(policy)
    except (ValueError,TypeError) as exc:
        raise ValueError("Missing valid SQS publisher resource policy") from exc
    statements=parsed.get("Statement",[])
    if isinstance(statements,dict):
        statements=[statements]
    for stmt in statements:
        if not isinstance(stmt,dict) or stmt.get("Effect")!="Allow":
            continue
        principal=stmt.get("Principal")
        service=principal.get("Service") if isinstance(principal,dict) else None
        if not _value_matches(service,"sns.amazonaws.com"):
            continue
        if not _value_matches(stmt.get("Action"),"sqs:SendMessage") and not _value_matches(stmt.get("Action"),"SQS:SendMessage"):
            continue
        if not _value_matches(stmt.get("Resource"),queue_arn):
            continue
        conditions=stmt.get("Condition",{})
        exact=conditions.get("ArnEquals",{}) if isinstance(conditions,dict) else {}
        if isinstance(exact,dict) and _value_matches(exact.get("aws:SourceArn"),topic_arn):
            return True
    raise ValueError("SQS must allow only verified SNS topic as publisher")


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
    return {"kms_encrypted":True,"dead_letter_queue_configured":True,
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
