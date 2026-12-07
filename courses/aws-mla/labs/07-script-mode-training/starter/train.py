"""A script-mode training script: logistic regression with early stopping and checkpoints.

SageMaker AI runs this file inside a framework container. Input channels arrive in
directories named by SM_CHANNEL_<NAME>, hyperparameters arrive as command-line arguments, and
whatever the script writes to SM_MODEL_DIR becomes model.tar.gz in S3. Checkpoints written to
/opt/ml/checkpoints are synced to S3, so a Spot interruption doesn't restart training.

Run it locally exactly as the container would:
    SM_CHANNEL_TRAIN=data/train SM_CHANNEL_VALIDATION=data/validation SM_MODEL_DIR=model \
        python train.py --epochs 60 --checkpoint-dir checkpoints
"""

import argparse
import csv
import json
import math
import os
import random
from pathlib import Path

MIN_DELTA = 1e-4  # a smaller drop in validation loss doesn't count as an improvement


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    # Hyperparameters: SageMaker passes each one as --name value.
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--learning-rate", type=float, default=0.05)
    parser.add_argument("--l2", type=float, default=0.001)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--patience", type=int, default=5)
    parser.add_argument("--seed", type=int, default=1)
    # Where SageMaker puts the data and where it collects the model.
    # TODO 1: inside the container the channels are not in data/. SageMaker sets
    # SM_CHANNEL_TRAIN and SM_CHANNEL_VALIDATION to the channel directories and SM_MODEL_DIR to
    # the directory it uploads as model.tar.gz. Use those environment variables as the
    # defaults, falling back to the local paths: os.environ.get("SM_CHANNEL_TRAIN", "data/train")
    parser.add_argument("--train", default="data/train")
    parser.add_argument("--validation", default="data/validation")
    parser.add_argument("--model-dir", default="model")
    parser.add_argument("--checkpoint-dir", default="/opt/ml/checkpoints")
    return parser.parse_args(argv)


# --------------------------------------------------------------------------- data and math


def load_channel(folder: str) -> tuple[list[list[float]], list[int]]:
    """Read every CSV file in a channel: the label first, no header."""
    features, labels = [], []
    files = sorted(Path(folder).glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"No CSV files in channel directory {folder!r}")
    for path in files:
        with path.open(newline="") as f:
            for row in csv.reader(f):
                labels.append(int(float(row[0])))
                features.append([float(v) for v in row[1:]])
    return features, labels


def predict(weights: list[float], bias: float, x: list[float]) -> float:
    z = bias + sum(w * v for w, v in zip(weights, x, strict=True))
    z = max(-35.0, min(35.0, z))
    return 1 / (1 + math.exp(-z))


def log_loss(weights, bias, features, labels) -> float:
    total = 0.0
    for x, y in zip(features, labels, strict=True):
        p = min(max(predict(weights, bias, x), 1e-12), 1 - 1e-12)
        total -= y * math.log(p) + (1 - y) * math.log(1 - p)
    return total / len(labels)


def roc_auc(labels: list[int], scores: list[float]) -> float:
    """Probability that a random positive scores higher than a random negative."""
    ranked = sorted(zip(scores, labels, strict=True))
    rank_sum, positives, i = 0.0, 0, 0
    while i < len(ranked):
        j = i
        while j < len(ranked) and ranked[j][0] == ranked[i][0]:
            j += 1
        average_rank = (i + j + 1) / 2  # ties share the average rank
        for _, label in ranked[i:j]:
            if label == 1:
                rank_sum += average_rank
                positives += 1
        i = j
    negatives = len(ranked) - positives
    return (rank_sum - positives * (positives + 1) / 2) / (positives * negatives)


def sgd_epoch(weights, bias, features, labels, args, epoch) -> float:
    """One pass of mini-batch gradient descent with L2 regularization; returns the new bias."""
    order = list(range(len(labels)))
    random.Random(args.seed + epoch).shuffle(order)  # the same order after a restart
    for start in range(0, len(order), args.batch_size):
        batch = order[start:start + args.batch_size]
        grad_w = [0.0] * len(weights)
        grad_b = 0.0
        for i in batch:
            error = predict(weights, bias, features[i]) - labels[i]
            for k, value in enumerate(features[i]):
                grad_w[k] += error * value
            grad_b += error
        for k in range(len(weights)):
            weights[k] -= args.learning_rate * (grad_w[k] / len(batch) + args.l2 * weights[k])
        bias -= args.learning_rate * grad_b / len(batch)
    return bias


# --------------------------------------------------------------------------- checkpoints and model


def save_checkpoint(folder: str, state: dict) -> None:
    """Write the training state after every epoch; write-then-rename so it's never half-written."""
    Path(folder).mkdir(parents=True, exist_ok=True)
    tmp = Path(folder) / "checkpoint.json.tmp"
    tmp.write_text(json.dumps(state))
    tmp.replace(Path(folder) / "checkpoint.json")


def load_checkpoint(folder: str) -> dict | None:
    path = Path(folder) / "checkpoint.json"
    return json.loads(path.read_text()) if path.is_file() else None


def save_model(folder: str, best: dict) -> None:
    Path(folder).mkdir(parents=True, exist_ok=True)
    (Path(folder) / "model.json").write_text(json.dumps(best, indent=2))


# --------------------------------------------------------------------------- training


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    features, labels = load_channel(args.train)
    val_features, val_labels = load_channel(args.validation)

    # TODO 4: Spot capacity can be reclaimed at any time, and SageMaker then restarts the job
    # with the files it synced from /opt/ml/checkpoints. Make the script resumable:
    #   - at the start, state = load_checkpoint(args.checkpoint_dir); if there is one, print
    #     that you resume and continue from it instead of the fresh state below,
    #   - after every epoch, save_checkpoint(args.checkpoint_dir, state),
    #   - if the checkpoint shows training had already stopped early (since_best >= patience),
    #     don't train any further.
    state = {"epoch": 0, "weights": [0.0] * len(features[0]), "bias": 0.0,
             "best": None, "best_loss": math.inf, "since_best": 0}

    weights, bias = state["weights"], state["bias"]
    for epoch in range(state["epoch"], args.epochs):
        bias = sgd_epoch(weights, bias, features, labels, args, epoch)
        train_loss = log_loss(weights, bias, features, labels)
        val_loss = log_loss(weights, bias, val_features, val_labels)
        val_auc = roc_auc(val_labels, [predict(weights, bias, x) for x in val_features])
        # TODO 2: SageMaker turns log lines into metrics with regular expressions, so print one
        # line per epoch in a fixed name=value format, and flush it:
        #   epoch=3 train:loss=0.4486 validation:loss=0.4283 validation:auc=0.8290
        print(f"Epoch {epoch}: validation AUC is {val_auc:.3f} and the loss {val_loss:.3f}")

        # TODO 3: early stopping. Keep the weights of the epoch with the lowest validation loss:
        # when val_loss < state["best_loss"] - MIN_DELTA, store a copy in state["best"] (as
        # below), update state["best_loss"] and reset state["since_best"] to 0; otherwise add 1
        # to state["since_best"]. Stop training once since_best reaches args.patience.
        state["best"] = {"weights": list(weights), "bias": bias, "epoch": epoch,
                         "validation_auc": val_auc}
        state.update(epoch=epoch + 1, weights=weights, bias=bias)

    save_model(args.model_dir, state["best"])
    print(f"Saved the model from epoch {state['best']['epoch']} to {args.model_dir}/model.json")


if __name__ == "__main__":
    main()
