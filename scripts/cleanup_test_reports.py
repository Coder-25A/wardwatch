"""Delete only the burst-test reports (area "Test Lane") from the WardWatch table.

Run without --delete first: it only lists what it would remove.
"""
import sys

import boto3
from boto3.dynamodb.conditions import Attr

TABLE = "wardwatch-ReportsTable-T2C9760SAN75"
session = boto3.Session(profile_name="wardwatch", region_name="ap-southeast-2")
table = session.resource("dynamodb").Table(TABLE)

found, kwargs = [], {"FilterExpression": Attr("area").eq("Test Lane")
                     & Attr("description").begins_with("Burst test report")}
while True:
    page = table.scan(**kwargs)
    found += page.get("Items", [])
    if "LastEvaluatedKey" not in page:
        break
    kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]

for item in found[:5]:
    print(" ", item["area"], "|", item["description"])
print(f"Test reports found: {len(found)}")

if "--delete" in sys.argv:
    with table.batch_writer() as batch:
        for item in found:
            batch.delete_item(Key={"id": item["id"]})
    print(f"Deleted {len(found)} test reports. Real reports were not touched.")
else:
    print("Nothing deleted. Run again with --delete to remove them.")