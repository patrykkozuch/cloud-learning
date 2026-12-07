# Segment VPCs with a Transit Gateway hub

A company runs three VPCs: **prod**, **dev** and **shared** services (directory, monitoring,
artifact cache). The rules from the security team:

- prod and dev both use shared services, so traffic must flow **prod ⇄ shared** and **dev ⇄ shared**;
- prod and dev must **never** talk to each other, even if someone adds a route by mistake in a VPC.

Peering would need a connection per pair and gets unmanageable as VPCs are added, so the network
team chose a **transit gateway** with two routing domains:

```mermaid
flowchart LR
  subgraph tgw[Transit gateway saa-hub]
    spokes[(Route table saa-spokes<br/>learns: shared)]
    sharedrt[(Route table saa-shared<br/>learns: prod, dev)]
  end
  prod[VPC prod 10.50.0.0/16] -- associated --> spokes
  dev[VPC dev 10.51.0.0/16] -- associated --> spokes
  shared[VPC shared 10.52.0.0/16] -- associated --> sharedrt
  shared -. propagates into .-> spokes
  prod -. propagates into .-> sharedrt
  dev -. propagates into .-> sharedrt
```

`vpcs.tf` creates the three VPCs. `hub.tf` has the transit gateway, with its default route table
turned off, the three VPC attachments and the routes in each VPC towards the hub. Fill in the
**TODOs** in `hub.tf`: the two route tables, the associations and the propagations. Then **Init**,
**Apply** and **Run checks**.

:::note About the emulator
The emulator keeps transit gateway route tables, associations and propagated routes like AWS
does, so the checks follow the routes hop by hop. It does not report the target of a VPC route
that points at a transit gateway, so **Plan** keeps listing the four `aws_route.to_hub` routes
as changing; on AWS they would show no changes. **Destroy** is slow here: the emulator removes
attachments faster than Terraform expects, so the first run can end with "couldn't find
resource" errors after a couple of minutes. Click **Destroy** again to finish the cleanup.
:::

**Explore:**

- After Apply, search the `saa-spokes` table:
  `aws ec2 search-transit-gateway-routes --transit-gateway-route-table-id <id> --filters Name=state,Values=active`.
  Which routes are `propagated`, and which attachment does each point to?
- Propagate `prod` into `saa-spokes` as well, apply and run the checks. Which check fails, and
  would the VPC route tables have stopped the traffic on their own?
- A fourth VPC, **staging**, should behave like dev. Which resources would you add?
