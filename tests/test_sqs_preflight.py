import json
import unittest
from unittest.mock import Mock
from sqs_preflight import check_queue, validate_queue_url

TOPIC="arn:aws:sns:us-east-1:123456789012:mailnado-events"
QUEUE="https://sqs.us-east-1.amazonaws.com/123456789012/mailnado-queue"
QUEUE_ARN="arn:aws:sqs:us-east-1:123456789012:mailnado-queue"
DLQ_ARN="arn:aws:sqs:us-east-1:123456789012:mailnado-dlq"

def attributes():
    return {"QueueArn":QUEUE_ARN,
            "KmsMasterKeyId":"alias/mailnado-sqs",
            "RedrivePolicy":json.dumps({"deadLetterTargetArn":DLQ_ARN,"maxReceiveCount":5}),
            "Policy":json.dumps({"Statement":[{"Effect":"Allow",
                "Principal":{"Service":"sns.amazonaws.com"},
                "Action":"sqs:SendMessage","Resource":QUEUE_ARN,
                "Condition":{"ArnEquals":{"aws:SourceArn":TOPIC}}}]})}

class QueuePreflightTests(unittest.TestCase):
    def client(self, values):
        mock=Mock()
        mock.get_queue_url.return_value={"QueueUrl":
            "https://sqs.us-east-1.amazonaws.com/123456789012/mailnado-dlq"}
        def get_attributes(**kwargs):
            if kwargs["QueueUrl"]==QUEUE:
                return {"Attributes":values}
            return {"Attributes":{"QueueArn":DLQ_ARN,
                "KmsMasterKeyId":"alias/mailnado-dlq",
                "MessageRetentionPeriod":"1209600"}}
        mock.get_queue_attributes.side_effect=get_attributes
        return mock
    def test_safe_queue_publisher_and_dead_letter_ready(self):
        self.assertTrue(validate_queue_url(QUEUE,TOPIC))
        mock=self.client(attributes())
        result=check_queue(mock,QUEUE,TOPIC)
        self.assertTrue(all(result.values()))
        self.assertEqual(mock.get_queue_attributes.call_count,2)
        mock.get_queue_url.assert_called_once_with(QueueName="mailnado-dlq",QueueOwnerAWSAccountId="123456789012")
    def test_wrong_queue_url_rejected_without_api_call(self):
        for value in ("http://sqs.us-east-1.amazonaws.com/123456789012/mailnado-queue",
                      "https://sqs.us-west-2.amazonaws.com/123456789012/mailnado-queue",
                      "https://sqs.us-east-1.amazonaws.com/999999999999/mailnado-queue",
                      "https://evil.test/123456789012/mailnado-queue",
                      "https://sqs.us-east-1.amazonaws.com/123456789012/mailnado-queue?x=1"):
            with self.subTest(value=value):
                mock=self.client(attributes())
                with self.assertRaises(ValueError):
                    check_queue(mock,value,TOPIC)
                mock.get_queue_attributes.assert_not_called()
    def test_missing_encryption_redrive_and_policy_denied(self):
        for key in ("KmsMasterKeyId","RedrivePolicy","Policy"):
            attrs=attributes()
            attrs.pop(key)
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    check_queue(self.client(attrs),QUEUE,TOPIC)
    def test_untrusted_sns_publisher_denied(self):
        attrs=attributes()
        policy=json.loads(attrs["Policy"])
        for condition in ({}, {"ArnEquals":{"aws:SourceArn":"arn:aws:sns:us-east-1:123456789012:other"}},
                          {"ArnLike":{"aws:SourceArn":"*"}}):
            with self.subTest(condition=condition):
                policy["Statement"][0]["Condition"]=condition
                attrs["Policy"]=json.dumps(policy)
                with self.assertRaises(ValueError):
                    check_queue(self.client(attrs),QUEUE,TOPIC)
    def test_separate_permissive_allow_never_bypasses_safe_sns_statement(self):
        for unsafe in (
            {"Effect":"Allow","Principal":"*","Action":"sqs:SendMessage",
             "Resource":QUEUE_ARN},
            {"Effect":"Allow","Principal":{"Service":"sns.amazonaws.com"},
             "Action":"sqs:SendMessage","Resource":QUEUE_ARN},
            {"Effect":"Allow","Principal":"*","Action":"sqs:*",
             "Resource":QUEUE_ARN},
            {"Effect":"Allow","Principal":"*","Action":"*",
             "Resource":QUEUE_ARN},
            {"Effect":"Allow","Principal":{"AWS":"*"},"Action":"sqs:SendMessage",
             "Resource":"*"},
            {"Effect":"Allow","Principal":{"Service":"sns.amazonaws.com"},
             "Action":"sqs:SendMessage","Resource":QUEUE_ARN,
             "Condition":{"ArnEquals":{"aws:SourceArn":TOPIC},
                          "StringEquals":{"aws:SourceAccount":"999999999999"}}}
        ):
            with self.subTest(unsafe=unsafe):
                attrs=attributes()
                policy=json.loads(attrs["Policy"])
                policy["Statement"].append(unsafe)
                attrs["Policy"]=json.dumps(policy)
                with self.assertRaises(ValueError):
                    check_queue(self.client(attrs),QUEUE,TOPIC)

    def test_exact_additional_source_account_condition_is_accepted(self):
        attrs=attributes()
        policy=json.loads(attrs["Policy"])
        policy["Statement"][0]["Condition"]["StringEquals"]={
            "aws:SourceAccount":"123456789012"}
        attrs["Policy"]=json.dumps(policy)
        self.assertTrue(check_queue(self.client(attrs),QUEUE,TOPIC)["publisher_restricted_to_topic"])

    def test_unrelated_non_send_permissions_do_not_bypass_required_sns_allow(self):
        attrs=attributes()
        policy=json.loads(attrs["Policy"])
        policy["Statement"].append({"Effect":"Allow",
            "Principal":{"AWS":"arn:aws:iam::123456789012:role/read-only"},
            "Action":"sqs:GetQueueAttributes","Resource":QUEUE_ARN})
        attrs["Policy"]=json.dumps(policy)
        self.assertTrue(check_queue(self.client(attrs),QUEUE,TOPIC)["publisher_restricted_to_topic"])

    def test_deleted_or_unprotected_dlq_rejects_consumer_startup(self):
        for bad in (
            {"QueueArn":"arn:aws:sqs:us-east-1:123456789012:missing",
             "KmsMasterKeyId":"alias/mailnado-dlq","MessageRetentionPeriod":"1209600"},
            {"QueueArn":DLQ_ARN,"MessageRetentionPeriod":"1209600"},
            {"QueueArn":DLQ_ARN,"KmsMasterKeyId":"alias/mailnado-dlq",
             "MessageRetentionPeriod":"60"},
        ):
            with self.subTest(bad=bad):
                client=self.client(attributes())
                original=client.get_queue_attributes.side_effect
                client.get_queue_attributes.side_effect=lambda **kwargs: (
                    {"Attributes":attributes()} if kwargs["QueueUrl"]==QUEUE
                    else {"Attributes":bad})
                with self.assertRaises(ValueError):
                    check_queue(client,QUEUE,TOPIC)

    def test_invalid_redrive_and_cross_account_queue_denied(self):
        for count in (0,1,2,11):
            attrs=attributes()
            attrs["RedrivePolicy"]=json.dumps({"deadLetterTargetArn":DLQ_ARN,
                                                  "maxReceiveCount":count})
            with self.subTest(count=count):
                with self.assertRaises(ValueError):
                    check_queue(self.client(attrs),QUEUE,TOPIC)
        attrs=attributes()
        attrs["QueueArn"]="arn:aws:sqs:us-east-1:999999999999:mailnado-queue"
        with self.assertRaises(ValueError):
            check_queue(self.client(attrs),QUEUE,TOPIC)
