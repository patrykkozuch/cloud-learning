# The website already sends click events to this stream, but nothing reads them yet.

resource "aws_s3_bucket" "lake" {
  bucket        = "saa-clickstream-lake"
  force_destroy = true # Lab only: lets Destroy delete the bucket with its objects.
}

# TODO (step 1): scale without capacity planning, keep records for 7 days, encrypt at rest.
resource "aws_kinesis_stream" "clicks" {
  name             = "saa-clicks"
  shard_count      = 1
  retention_period = 24

  stream_mode_details {
    stream_mode = "PROVISIONED"
  }
}

# TODO (step 2): a role that Firehose assumes, allowed to read the stream and write to the bucket.

# TODO (steps 3-5): a Firehose stream named saa-clicks-to-lake that reads from the stream and
# writes compressed, date-partitioned files to the bucket within 15 seconds.
