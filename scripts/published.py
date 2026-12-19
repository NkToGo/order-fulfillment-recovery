"""Include only the published example inputs and records in portable copies."""

from pathlib import Path

from .verify_case import EXTRACT_SHA256, checked_bytes


ROOT = Path(__file__).resolve().parents[1]
INPUTS = {
    "cases/string-lights/orders.csv": EXTRACT_SHA256,
    "cases/string-lights/receipts.csv":
        "4b0cfd53ab177375821c73bc5ba096e1a3d24800ec2e95283228cc39143a1155",
    "cases/string-lights/scenario.json":
        "a0b5ba36ff4ef29f3fdef10f1953b008e35fbc60eaf649f69089179846fe611d",
    "cases/string-lights/supplier-conflict.txt":
        "b22a982f1a21e55d67e184b764babe84d65f2ff0e524547afef81698fa9e8729",
    "cases/string-lights/supplier.txt":
        "3bb5d46fcbd09976ceb96921cca48afeec04e2e7e11138b6d884426dc0df16fc",
    "evaluation/actions.jsonl":
        "d35ab123483c2417adc92e6a2bca18ea74c5862e98a2d3cf367e30afe2b543fe",
    "evaluation/cases.json":
        "e7de33b44953e5ee8c11a41da03f2238954850b7936a9ad162167eae16652d58",
    "evaluation/holdout/inputs.json":
        "cb716780c5ee8ef1de82156f804efe97ac76c544ee6e1e2a85456752f8144f1d",
    "evaluation/holdout/observations.jsonl":
        "4771ba82269c7964a6eec1ec34e85d7562891e03953fbd5e98449b2c82a7fc6a",
    "evaluation/holdout/targets.json":
        "d3cac2ed2e36555b12d572d0cf411eb6f1b3295df75358179c3464c9bf4729be",
}


def published_inputs() -> dict[Path, bytes]:
    return {Path(name): checked_bytes(ROOT / name, digest) for name, digest in INPUTS.items()}
