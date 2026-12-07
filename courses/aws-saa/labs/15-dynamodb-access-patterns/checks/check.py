"""Checks for the DynamoDB access patterns lab.

Usage: check.py capacity|by-date|by-status|ttl|pitr|stream|patterns
"""

import sys

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

TABLE = "saa-orders"

ddb = aws("dynamodb")


def table():
    try:
        return ddb.describe_table(TableName=TABLE)["Table"]
    except ClientError as error:
        if error.response["Error"]["Code"] == "ResourceNotFoundException":
            fail(f"No DynamoDB table named {TABLE}. Run Apply and fix any errors it reports.")
        raise


def key_names(schema):
    return {key["KeyType"]: key["AttributeName"] for key in schema}


def attribute_type(t, name):
    return {a["AttributeName"]: a["AttributeType"] for a in t["AttributeDefinitions"]}.get(name)


def index(t, kind, name, label, fix):
    found = {i["IndexName"]: i for i in t.get(kind, [])}
    expect(name in found, f"{TABLE} has no {label} named {name}. {fix}")
    return found[name]


step = sys.argv[1]

if step == "capacity":
    t = table()
    keys = key_names(t["KeySchema"])
    expect(keys == {"HASH": "customer_id", "RANGE": "order_id"},
           f"The table's primary key changed to {keys}. Keep customer_id as the partition key and order_id as the "
           "sort key: the service reads single orders with them.")
    mode = t.get("BillingModeSummary", {}).get("BillingMode", "PROVISIONED")
    expect(mode == "PAY_PER_REQUEST", f"{TABLE} uses {mode} capacity: a sustained spike above 5 writes per "
           "second gets throttled. Set billing_mode = \"PAY_PER_REQUEST\" and remove read_capacity and write_capacity.")
    print(f"{TABLE} uses on-demand capacity with customer_id + order_id as its primary key")

elif step == "by-date":
    t = table()
    lsi = index(t, "LocalSecondaryIndexes", "by-date", "local secondary index",
                "Add a local_secondary_index block with range_key = \"created_at\". Terraform replaces the table: "
                "a local secondary index can only be created together with its table.")
    keys = key_names(lsi["KeySchema"])
    expect(keys.get("RANGE") == "created_at", f"by-date sorts on {keys.get('RANGE')}; use range_key = \"created_at\".")
    expect(attribute_type(t, "created_at") == "S", "Declare created_at as a string attribute (type = \"S\"): "
           "ISO 8601 timestamps sort correctly as strings.")
    print("by-date lists a customer's orders by creation time")

elif step == "by-status":
    t = table()
    gsi = index(t, "GlobalSecondaryIndexes", "by-status", "global secondary index",
                "Add a global_secondary_index block with key_schema blocks for status (HASH) and created_at (RANGE).")
    keys = key_names(gsi["KeySchema"])
    expect(keys.get("HASH") == "status", f"by-status is partitioned by {keys.get('HASH')}; partition it by status.")
    expect(keys.get("RANGE") == "created_at", "by-status needs created_at as its sort key, so that the oldest "
           "orders in a status come first.")
    projection = gsi["Projection"]
    if projection["ProjectionType"] == "INCLUDE":
        extra = ", ".join(projection.get("NonKeyAttributes", [])) or "nothing else"
        print(f"by-status lists orders in a status, oldest first, projecting the keys and {extra}")
    else:
        print(f"by-status lists orders in a status, oldest first ({projection['ProjectionType']} projection)")

elif step == "ttl":
    table()
    ttl = ddb.describe_time_to_live(TableName=TABLE)["TimeToLiveDescription"]
    status = ttl.get("TimeToLiveStatus")
    expect(status in ("ENABLED", "ENABLING"), f"Time to Live is {status} on {TABLE}. Add a ttl block with "
           "attribute_name = \"expires_at\" and enabled = true.")
    expect(ttl.get("AttributeName") == "expires_at",
           f"TTL reads the {ttl.get('AttributeName')} attribute; the service writes expiry times to expires_at.")
    print("Draft orders expire automatically through TTL on expires_at")

elif step == "pitr":
    table()
    backups = ddb.describe_continuous_backups(TableName=TABLE)["ContinuousBackupsDescription"]
    pitr = backups.get("PointInTimeRecoveryDescription", {})
    expect(pitr.get("PointInTimeRecoveryStatus") == "ENABLED", f"Point-in-time recovery is off for {TABLE}. "
           "Add a point_in_time_recovery block with enabled = true.")
    print(f"{TABLE} can be restored to any second of the last {pitr.get('RecoveryPeriodInDays', 35)} days")

elif step == "stream":
    t = table()
    stream = t.get("StreamSpecification", {})
    expect(stream.get("StreamEnabled"), f"{TABLE} has no stream. Set stream_enabled = true.")
    view = stream.get("StreamViewType")
    expect(view == "NEW_AND_OLD_IMAGES", f"The stream records {view}; the order events consumer compares the "
           "item before and after each change, so it needs NEW_AND_OLD_IMAGES.")
    print(f"{TABLE} streams every change with its old and new image")

elif step == "patterns":
    t = table()
    lsi_names = {i["IndexName"] for i in t.get("LocalSecondaryIndexes", [])}
    gsi_names = {i["IndexName"] for i in t.get("GlobalSecondaryIndexes", [])}
    expect("by-date" in lsi_names and "by-status" in gsi_names, "Add the by-date and by-status indexes first (see the checks above).")
    samples = [
        ("o-check-1", "2026-01-01T10:00:00Z", "CHECK_PENDING"),
        ("o-check-2", "2026-01-03T10:00:00Z", "CHECK_DONE"),
        ("o-check-3", "2026-01-02T10:00:00Z", "CHECK_PENDING"),
    ]
    customer = "c-lab-check"
    try:
        for order_id, created, status in samples:
            ddb.put_item(TableName=TABLE, Item={
                "customer_id": {"S": customer}, "order_id": {"S": order_id},
                "created_at": {"S": created}, "status": {"S": status}, "total": {"N": "1"},
            })
        newest_first = ddb.query(
            TableName=TABLE, IndexName="by-date", KeyConditionExpression="customer_id = :c",
            ExpressionAttributeValues={":c": {"S": customer}}, ScanIndexForward=False,
        )["Items"]
        order = [item["order_id"]["S"] for item in newest_first]
        expect(order == ["o-check-2", "o-check-3", "o-check-1"],
               f"Querying by-date newest first returned {order}.")
        pending = ddb.query(
            TableName=TABLE, IndexName="by-status", KeyConditionExpression="#s = :s",
            ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":s": {"S": "CHECK_PENDING"}},
        )["Items"]
        order = [item["order_id"]["S"] for item in pending]
        expect(order == ["o-check-1", "o-check-3"], f"Querying by-status for one status returned {order}.")
    except ClientError as error:
        fail(f"The test queries failed: {error.response['Error']['Message']}")
    finally:
        for order_id, _, _ in samples:
            ddb.delete_item(TableName=TABLE, Key={"customer_id": {"S": customer}, "order_id": {"S": order_id}})
    print("Test orders came back newest first by customer, and oldest first by status")

else:
    fail(f"Unknown step {step}")
