# Build the event-driven fulfilment workflow described in the README:
#
# - an EventBridge event bus and a rule for OrderPlaced events,
# - a Step Functions state machine that records the order and notifies the warehouse,
#   with retries and a failure path, using service integrations (no Lambda functions),
# - least-privilege IAM roles for the state machine and for EventBridge,
# - a dead-letter queue for events that EventBridge cannot deliver.
#
# Split the code over several files if you like.
