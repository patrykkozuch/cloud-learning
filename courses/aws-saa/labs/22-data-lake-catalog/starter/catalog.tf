# Catalog and govern the sales data lake described in the README:
#
# - a Glue database for the sales data,
# - a crawler that catalogs the raw order exports every night, with its own
#   least-privilege role,
# - a table for the curated Parquet orders, partitioned by day, with partition projection,
# - Lake Formation settings, the registered lake location, and the permissions that the
#   crawler and the analysts need.
#
# Split the code over several files if you like.
