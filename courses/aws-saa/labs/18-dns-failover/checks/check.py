"""Checks for the DNS failover lab.

Usage: check.py zone|health-check|failover|ttl|apex|canary
"""

import sys

from cloudlearn.checks import aws, expect, fail

ZONE = "saa-shop.example."
PRIMARY_IP = "192.0.2.10"
STANDBY_IP = "198.51.100.10"

r53 = aws("route53")


def zone():
    for page in r53.get_paginator("list_hosted_zones").paginate():
        for z in page["HostedZones"]:
            if z["Name"] == ZONE:
                return z
    fail(f"No hosted zone named {ZONE.rstrip('.')}. Run Apply and fix any errors it reports.")


def records(name, rtype="A"):
    z = zone()
    found = []
    for page in r53.get_paginator("list_resource_record_sets").paginate(HostedZoneId=z["Id"]):
        for rr in page["ResourceRecordSets"]:
            if rr["Name"] == name and rr["Type"] == rtype:
                found.append(rr)
    return found


def values(rr):
    return [r["Value"] for r in rr.get("ResourceRecords", [])]


def www_records():
    found = records(f"www.{ZONE}")
    expect(found, "There is no A record for www.saa-shop.example. Run Apply and fix any errors it reports.")
    by_role = {rr.get("Failover"): rr for rr in found if rr.get("Failover")}
    expect(by_role, "www.saa-shop.example uses simple routing, so it keeps answering with the primary site when it "
           "is down. Replace it with two failover records: PRIMARY and SECONDARY.")
    return by_role


step = sys.argv[1]

if step == "zone":
    z = zone()
    expect(not z.get("Config", {}).get("PrivateZone"), "saa-shop.example must be a public hosted zone.")
    print(f"The public hosted zone saa-shop.example exists ({z['Id'].split('/')[-1]})")

elif step == "health-check":
    primary = www_records().get("PRIMARY")
    expect(primary, "There is no PRIMARY failover record for www.saa-shop.example.")
    hc_id = primary.get("HealthCheckId")
    expect(hc_id, "The PRIMARY record has no health check, so Route 53 never knows when to fail over. Set "
           "health_check_id on it.")
    config = r53.get_health_check(HealthCheckId=hc_id)["HealthCheck"]["HealthCheckConfig"]
    target = config.get("IPAddress") or config.get("FullyQualifiedDomainName")
    expect(config.get("IPAddress") == PRIMARY_IP or config.get("FullyQualifiedDomainName") == "www.saa-shop.example",
           f"The health check watches {target}; it should check the primary site ({PRIMARY_IP}).")
    expect(config.get("Type") in ("HTTPS", "HTTPS_STR_MATCH"), f"The health check uses {config.get('Type')}; the "
           "site serves HTTPS, so check it over HTTPS.")
    expect(config.get("ResourcePath") == "/health", "The health check should request the /health endpoint, which "
           "tests the application and its database rather than just the web server.")
    threshold = config.get("FailureThreshold", 3)
    interval = config.get("RequestInterval", 30)
    expect(threshold * interval <= 90, f"The health check needs {threshold} failures {interval} seconds apart "
           f"({threshold * interval} seconds) to mark the site unhealthy; keep it at 90 seconds or less.")
    print(f"Route 53 checks https://{PRIMARY_IP}/health every {interval} seconds")

elif step == "failover":
    by_role = www_records()
    expect(set(by_role) == {"PRIMARY", "SECONDARY"}, f"www.saa-shop.example has {sorted(by_role)} failover records; "
           "it needs one PRIMARY and one SECONDARY.")
    expect(values(by_role["PRIMARY"]) == [PRIMARY_IP],
           f"The PRIMARY record answers {values(by_role['PRIMARY'])}; it should answer {PRIMARY_IP}.")
    expect(values(by_role["SECONDARY"]) == [STANDBY_IP],
           f"The SECONDARY record answers {values(by_role['SECONDARY'])}; it should answer {STANDBY_IP}.")
    expect(by_role["PRIMARY"].get("HealthCheckId"), "The PRIMARY record needs a health check.")
    print(f"www.saa-shop.example answers {PRIMARY_IP} while it is healthy, otherwise {STANDBY_IP}")

elif step == "ttl":
    by_role = www_records()
    for role, rr in by_role.items():
        ttl = rr.get("TTL", 0)
        expect(ttl <= 60, f"The {role} record has a TTL of {ttl} seconds: resolvers would keep sending users to a "
               "failed site that long after failover. Use 60 seconds or less.")
    print("Resolvers re-ask within a minute, so failover reaches users quickly")

elif step == "apex":
    apex = records(ZONE)
    expect(apex, "The zone apex saa-shop.example has no A record, so typing saa-shop.example in a browser fails.")
    target = apex[0].get("AliasTarget")
    expect(target, "The apex A record is a plain record. Use an alias to www.saa-shop.example so it follows the "
           "failover too (a CNAME is not allowed at the apex).")
    expect(target["DNSName"].rstrip(".") == "www.saa-shop.example",
           f"The apex alias points to {target['DNSName']}; point it at www.saa-shop.example.")
    expect(target.get("EvaluateTargetHealth"), "Set evaluate_target_health = true on the apex alias, so it follows "
           "the health of the records it points to.")
    print("saa-shop.example is an alias for www.saa-shop.example")

elif step == "canary":
    api = records(f"api.{ZONE}")
    weighted = {tuple(values(rr)): rr.get("Weight") for rr in api if rr.get("Weight") is not None}
    expect(weighted, "api.saa-shop.example uses simple routing. Create two weighted records, one per version.")
    blue, green = weighted.get(("192.0.2.20",)), weighted.get(("192.0.2.30",))
    expect(blue is not None and green is not None, "The weighted api records must answer 192.0.2.20 (blue) and "
           "192.0.2.30 (green).")
    expect(blue + green > 0 and green * 10 == blue + green, f"Weights are blue {blue} and green {green}; green should "
           "receive 10% of answers (for example 90 and 10).")
    print("api.saa-shop.example sends 90% of answers to blue and 10% to green")

else:
    fail(f"Unknown step {step}")
