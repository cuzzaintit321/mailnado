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
        mock.get_queue_attributes.return_value={"Attributes":values}
        return mock
    def test_safe_queue_publisher_and_dead_letter_ready(self):
        self.assertTrue(validate_queue_url(QUEUE,TOPIC))
        mock=self.client(attributes())
        result=check_queue(mock,QUEUE,TOPIC)
        self.assertTrue(all(result.values()))
        mock.get_queue_attributes.assert_called_once()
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
