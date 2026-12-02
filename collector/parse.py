"""Binance combined-stream message -> (stream, row tuple matching config.SCHEMAS)."""
import json


def parse(msg: str, recv_ns: int):
    d = json.loads(msg)
    stream, x = d["stream"].split("@", 1)[1], d["data"]
    if stream == "bookTicker":  # spot carries no exchange time: T is absent -> null
        return stream, (recv_ns, x.get("T"), x["u"],
                        float(x["b"]), float(x["B"]), float(x["a"]), float(x["A"]))
    if stream == "aggTrade":
        return stream, (recv_ns, x["T"], x["E"], x["a"], float(x["p"]), float(x["q"]),
                        x["f"], x["l"], bool(x["m"]))
    raise ValueError(f"unexpected stream {stream!r}")
