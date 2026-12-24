"""Export a fine-tuned model to ONNX, the format FastEmbed runs: python training/export.py model|reranker"""
import shutil
import sys
from pathlib import Path

import torch
from transformers import AutoModel, AutoModelForSequenceClassification

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from furniture_search.data import ARTIFACTS

source = ARTIFACTS / "finetune" / sys.argv[1]
target = ARTIFACTS / "finetune" / {"model": "onnx", "reranker": "onnx_reranker"}[sys.argv[1]]
kind, output = (AutoModel, "last_hidden_state") if sys.argv[1] == "model" else (AutoModelForSequenceClassification, "logits")
model = kind.from_pretrained(source, attn_implementation="eager").eval()
target.mkdir(parents=True, exist_ok=True)
names = ["input_ids", "attention_mask", "token_type_ids"]


class Plain(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.model = model

    def forward(self, input_ids, attention_mask, token_type_ids):
        return self.model(input_ids=input_ids, attention_mask=attention_mask, token_type_ids=token_type_ids)[output]


ids = torch.randint(1000, 2000, (2, 16))
axes = {n: {0: "batch", 1: "tokens"} for n in names} | {output: {0: "batch"} | ({1: "tokens"} if sys.argv[1] == "model" else {})}
torch.onnx.export(Plain(), (ids, torch.ones_like(ids), torch.zeros_like(ids)), str(target / "model.onnx"),
                  input_names=names, output_names=[output], dynamic_axes=axes, opset_version=17, dynamo=False)
for f in source.iterdir():
    if f.suffix in (".json", ".txt"):
        shutil.copy(f, target)
print("exported", target)
