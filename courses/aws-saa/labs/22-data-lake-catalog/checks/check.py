"""Checks for the data lake catalog lab.

Usage: check.py crawler|crawler-role|table|projection|governance|grants
"""

import fnmatch
import json
import sys
from urllib.parse import unquote

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

BUCKET = "saa-sales-lake"
DATABASE = "saa_sales"
CRAWLER = "saa-raw-orders"
CRAWLER_ROLE = "saa-glue-crawler"
TABLE = "orders"
ANALYSTS = "saa-analysts"
LAKE_ADMIN = "saa-lake-admin"
GLUE_SERVICE_POLICY = "arn:aws:iam::aws:policy/service-role/AWSGlueServiceRole"
RAW = f"s3://{BUCKET}/raw/orders"
CURATED = f"s3://{BUCKET}/curated/orders"
COLUMNS = {
    "order_id": "string",
    "customer_email": "string",
    "country": "string",
    "total": "decimal",
    "order_ts": "timestamp",
}

glue = aws("glue")
iam = aws("iam")
lf = aws("lakeformation")


def as_list(value):
    return value if isinstance(value, list) else [value]


def document(raw):
    if isinstance(raw, str):
        raw = json.loads(unquote(raw))
    return raw


def role_arn(name):
    try:
        return iam.get_role(RoleName=name)["Role"]["Arn"]
    except ClientError:
        fail(f"No IAM role named {name}. Run Apply and fix any errors it reports.")


def database():
    try:
        return glue.get_database(Name=DATABASE)["Database"]
    except ClientError:
        fail(f"No Glue database named {DATABASE}. Add an aws_glue_catalog_database.")


def table():
    database()
    try:
        return glue.get_table(DatabaseName=DATABASE, Name=TABLE)["Table"]
    except ClientError:
        fail(f"No table named {TABLE} in {DATABASE}. Add an aws_glue_catalog_table for the curated orders.")


def crawler():
    try:
        return glue.get_crawler(Name=CRAWLER)["Crawler"]
    except ClientError:
        fail(f"No crawler named {CRAWLER}. Add an aws_glue_crawler.")


def nightly_at_two(expression):
    """Is the schedule cron(0 2 * * ? *), in any of its equivalent spellings?"""
    expression = " ".join((expression or "").split())
    if not (expression.startswith("cron(") and expression.endswith(")")):
        return False
    fields = expression[5:-1].split()
    if len(fields) != 6:
        return False
    minute, hour, day, month, weekday, year = fields
    return (
        minute in ("0", "00")
        and hour in ("2", "02")
        and month == "*"
        and year == "*"
        and {day, weekday} == {"*", "?"}
    )


def policy_statements(name):
    """Statements of the role's inline and customer managed policies, and its AWS managed policy ARNs."""
    statements, aws_managed = [], []
    try:
        for policy_name in iam.list_role_policies(RoleName=name)["PolicyNames"]:
            raw = iam.get_role_policy(RoleName=name, PolicyName=policy_name)["PolicyDocument"]
            statements += as_list(document(raw).get("Statement", []))
        for attached in iam.list_attached_role_policies(RoleName=name)["AttachedPolicies"]:
            arn = attached["PolicyArn"]
            if arn.startswith("arn:aws:iam::aws:policy/"):
                aws_managed.append(arn)
                continue
            policy = iam.get_policy(PolicyArn=arn)["Policy"]
            version = iam.get_policy_version(PolicyArn=arn, VersionId=policy["DefaultVersionId"])
            statements += as_list(document(version["PolicyVersion"]["Document"]).get("Statement", []))
    except ClientError:
        fail(f"Cannot read the policies of role {name}. Run Apply and fix any errors it reports.")
    return statements, aws_managed


def allowed(statements, action, resource):
    def matches(patterns, value):
        return any(fnmatch.fnmatchcase(value.lower(), p.lower()) for p in as_list(patterns))

    decision = False
    for st in statements:
        if not matches(st.get("Action", []), action) or not matches(st.get("Resource", []), resource):
            continue
        if st.get("Effect") == "Deny":
            return False
        decision = True
    return decision


def permissions():
    """Every Lake Formation permission, as (principal, resource, permissions, grantable) tuples."""
    entries, token = [], None
    while True:
        page = lf.list_permissions(**({"NextToken": token} if token else {}))
        for entry in page.get("PrincipalResourcePermissions", []):
            entries.append((
                entry.get("Principal", {}).get("DataLakePrincipalIdentifier", ""),
                entry.get("Resource", {}),
                set(entry.get("Permissions", [])),
                set(entry.get("PermissionsWithGrantOption", []) or []),
            ))
        token = page.get("NextToken")
        if not token:
            return entries


def granted(entries, principal, kind, key, value):
    """Union of the permissions (and grantable permissions) the principal has on one resource."""
    perms, grantable = set(), set()
    for who, resource, p, g in entries:
        if who == principal and resource.get(kind, {}).get(key) == value:
            perms |= p
            grantable |= g
    return perms, grantable


step = sys.argv[1]

if step == "crawler":
    database()
    c = crawler()
    expect(c.get("DatabaseName") == DATABASE,
           f"{CRAWLER} writes its tables to {c.get('DatabaseName') or 'no database'}; it should use {DATABASE}.")
    paths = [t.get("Path", "").rstrip("/") for t in c.get("Targets", {}).get("S3Targets", [])]
    expect(paths, f"{CRAWLER} has no S3 target. Add an s3_target for {RAW}/.")
    expect(paths == [RAW], f"{CRAWLER} crawls {', '.join(paths)}. Crawl only the raw exports in {RAW}/: the "
           "curated table is defined in Terraform, not discovered.")
    expect(c.get("TablePrefix") == "raw_", f"{CRAWLER} has table prefix '{c.get('TablePrefix') or ''}'; use raw_ "
           "so raw tables are easy to tell apart from curated ones.")
    expression = c.get("Schedule", {}).get("ScheduleExpression", "")
    expect(expression, f"{CRAWLER} has no schedule, so the catalog only changes when someone runs it by hand.")
    expect(nightly_at_two(expression), f"{CRAWLER} runs on {expression}. Run it every day at 02:00 UTC: "
           "cron(0 2 * * ? *).")
    recrawl = c.get("RecrawlPolicy", {}).get("RecrawlBehavior", "CRAWL_EVERYTHING")
    expect(recrawl == "CRAWL_NEW_FOLDERS_ONLY", f"{CRAWLER} re-reads every file on every run ({recrawl}). Use an "
           "incremental crawl: recrawl_behavior = \"CRAWL_NEW_FOLDERS_ONLY\".")
    print(f"{CRAWLER} catalogs {RAW}/ into {DATABASE} every night at 02:00 UTC, crawling only new folders")

elif step == "crawler-role":
    c = crawler()
    name = c.get("Role", "").split("/")[-1]
    expect(name == CRAWLER_ROLE, f"{CRAWLER} runs as {name or 'no role'}; give it its own role named {CRAWLER_ROLE}.")
    role = iam.get_role(RoleName=name)["Role"]
    trust = document(role["AssumeRolePolicyDocument"])
    services = [s for st in as_list(trust.get("Statement", []))
                for s in as_list(st.get("Principal", {}).get("Service", []))]
    expect("glue.amazonaws.com" in services, f"{CRAWLER_ROLE} does not trust glue.amazonaws.com, so Glue cannot "
           "use it.")
    statements, aws_managed = policy_statements(name)
    expect(GLUE_SERVICE_POLICY in aws_managed, f"Attach the AWS managed policy AWSGlueServiceRole to {CRAWLER_ROLE}: "
           "a crawler needs it for the Data Catalog and CloudWatch Logs.")
    broad = [arn.split("/")[-1] for arn in aws_managed if "S3" in arn or "Administrator" in arn or "PowerUser" in arn]
    expect(not broad, f"{CRAWLER_ROLE} has {', '.join(broad)} attached. Grant read access to the raw exports only.")
    bucket_arn = f"arn:aws:s3:::{BUCKET}"
    raw_object = f"{bucket_arn}/raw/orders/ingest_date=2026-12-01/orders-0001.csv"
    expect(allowed(statements, "s3:GetObject", raw_object),
           f"{CRAWLER_ROLE} cannot read the raw exports: allow s3:GetObject on {bucket_arn}/raw/orders/*.")
    expect(allowed(statements, "s3:ListBucket", bucket_arn),
           f"{CRAWLER_ROLE} cannot list the bucket: allow s3:ListBucket on {bucket_arn}.")
    for action, resource in (("s3:GetObject", f"{bucket_arn}/curated/orders/order_date=2026-12-01/part-0.parquet"),
                             ("s3:GetObject", f"{bucket_arn}/finance/payroll.csv"),
                             ("s3:PutObject", raw_object),
                             ("s3:DeleteObject", raw_object),
                             ("s3:GetObject", "arn:aws:s3:::another-bucket/data.csv")):
        expect(not allowed(statements, action, resource), f"{CRAWLER_ROLE} allows {action} on "
               f"{resource.split(':::')[-1]}. A crawler only reads: allow s3:GetObject on the raw orders prefix "
               "and nothing more.")
    print(f"{CRAWLER_ROLE} is trusted by Glue and can only read the raw order exports")

elif step == "table":
    t = table()
    sd = t.get("StorageDescriptor", {})
    location = sd.get("Location", "").rstrip("/")
    expect(location == CURATED, f"{TABLE} points to {location or 'no location'}; it should point to {CURATED}/.")
    formats = " ".join([sd.get("InputFormat", ""), sd.get("SerdeInfo", {}).get("SerializationLibrary", "")])
    expect("parquet" in formats.lower(), f"{TABLE} does not read Parquet. Use the Parquet input format, output "
           "format and SerDe (see the hints).")
    keys = [k.get("Name") for k in t.get("PartitionKeys", [])]
    expect(keys == ["order_date"], f"{TABLE} is partitioned by {', '.join(keys) or 'nothing'}; partition it by "
           "order_date, the folder name in curated/orders/order_date=YYYY-MM-DD/.")
    columns = {c.get("Name"): c.get("Type", "").lower() for c in sd.get("Columns", [])}
    expect("order_date" not in columns, "order_date is both a column and a partition key. Keep it as a partition "
           "key only: its value comes from the folder name, not from the files.")
    missing = [name for name in COLUMNS if name not in columns]
    expect(not missing, f"{TABLE} has no column {', '.join(missing)}.")
    wrong = [f"{name} ({columns[name]})" for name, kind in COLUMNS.items() if not columns[name].startswith(kind)]
    expect(not wrong, f"Check the types of {', '.join(wrong)}: the README lists the type of each column.")
    print(f"{TABLE} reads the curated Parquet files in {CURATED}/, partitioned by order_date")

elif step == "projection":
    params = table().get("Parameters", {})
    expect(str(params.get("projection.enabled", "")).lower() == "true",
           f"Partition projection is off for {TABLE}. Set the table parameter projection.enabled to \"true\".")
    expect(params.get("projection.order_date.type") == "date",
           "Project order_date as a date: projection.order_date.type = \"date\".")
    expect(params.get("projection.order_date.format") == "yyyy-MM-dd",
           "The folders are named like order_date=2026-12-01, so set projection.order_date.format to \"yyyy-MM-dd\".")
    bounds = [b.strip() for b in params.get("projection.order_date.range", "").split(",")]
    expect(len(bounds) == 2 and bounds[0] == "2024-01-01" and bounds[1].upper() == "NOW",
           "Set projection.order_date.range to \"2024-01-01,NOW\", so the range grows by itself every day.")
    template = params.get("storage.location.template", "").rstrip("/")
    expected = f"{CURATED}/order_date=${{order_date}}"
    expect(template == expected, f"storage.location.template is '{template}'; it should be {expected}/ "
           "(in Terraform, write $${order_date} so the ${ } is not treated as an interpolation).")
    print("Athena calculates the order_date partitions from the table settings: no crawler or MSCK REPAIR TABLE "
          "needed for new days")

elif step == "governance":
    admin_arn = role_arn(LAKE_ADMIN)
    settings = lf.get_data_lake_settings()["DataLakeSettings"]
    admins = [a.get("DataLakePrincipalIdentifier") for a in settings.get("DataLakeAdmins", [])]
    expect(admin_arn in admins, f"{LAKE_ADMIN} is not a data lake administrator. Add it to the admins of an "
           "aws_lakeformation_data_lake_settings resource.")
    for kind in ("CreateDatabaseDefaultPermissions", "CreateTableDefaultPermissions"):
        principals = [p.get("Principal", {}).get("DataLakePrincipalIdentifier") for p in settings.get(kind) or []]
        expect("IAM_ALLOWED_PRINCIPALS" not in principals, f"{kind} still grants IAM_ALLOWED_PRINCIPALS, so IAM "
               "policies alone control access to new databases and tables. Remove that default.")
    registered = [r.get("ResourceArn") for r in lf.list_resources().get("ResourceInfoList", [])]
    expect(f"arn:aws:s3:::{BUCKET}" in registered, f"The {BUCKET} bucket is not registered with Lake Formation. "
           "Add an aws_lakeformation_resource.")
    database()
    legacy = [r for who, r, _, _ in permissions()
              if who == "IAM_ALLOWED_PRINCIPALS" and r.get("Database", {}).get("Name") == DATABASE]
    expect(not legacy, f"{DATABASE} grants IAM_ALLOWED_PRINCIPALS access because it was created before the "
           "default changed. Make the database depend on the Lake Formation settings and recreate it.")
    print(f"Lake Formation governs {BUCKET}: {LAKE_ADMIN} administers it and new databases and tables are not "
          "open to IAM_ALLOWED_PRINCIPALS")

elif step == "grants":
    crawler_arn = role_arn(CRAWLER_ROLE)
    analysts_arn = role_arn(ANALYSTS)
    entries = permissions()
    perms, grantable = granted(entries, crawler_arn, "Database", "Name", DATABASE)
    expect("CREATE_TABLE" in perms or "ALL" in perms,
           f"{CRAWLER_ROLE} cannot create tables in {DATABASE}. Grant it CREATE_TABLE on the database.")
    expect(not perms & {"ALL", "DROP"}, f"{CRAWLER_ROLE} has {', '.join(sorted(perms & {'ALL', 'DROP'}))} on "
           f"{DATABASE}. A crawler needs CREATE_TABLE (plus ALTER and DESCRIBE to update its tables), not the "
           "right to drop the database.")
    location, _ = granted(entries, crawler_arn, "DataLocation", "ResourceArn", f"arn:aws:s3:::{BUCKET}")
    expect("DATA_LOCATION_ACCESS" in location, f"{CRAWLER_ROLE} has no DATA_LOCATION_ACCESS on the registered "
           f"{BUCKET} location, so it cannot create tables that point into the lake.")
    a_perms, a_grantable = granted(entries, analysts_arn, "Database", "Name", DATABASE)
    expect("DESCRIBE" in a_perms, f"{ANALYSTS} cannot see {DATABASE}. Grant it DESCRIBE on the database.")
    extra = a_perms - {"DESCRIBE"}
    expect(not extra, f"{ANALYSTS} has {', '.join(sorted(extra))} on {DATABASE}. Analysts only need to find the "
           "database; access to tables is granted per table.")
    a_location, _ = granted(entries, analysts_arn, "DataLocation", "ResourceArn", f"arn:aws:s3:::{BUCKET}")
    expect(not a_location, f"{ANALYSTS} has data location permissions. Only principals that create tables need "
           "them; analysts query through table permissions.")
    expect(not grantable and not a_grantable, "A grant uses permissions_with_grant_option, so its holder could "
           "pass the permissions on. Leave grant options to the data lake administrators.")
    print(f"{CRAWLER_ROLE} can create tables in the lake and {ANALYSTS} can find {DATABASE}, and no more")

else:
    fail(f"Unknown step {step}")
