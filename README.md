---
license: apache-2.0
base_model: Qwen/Qwen3.5-2B
library_name: peft
tags:
  - grafana
  - prometheus
  - observability
  - sre
  - tool-use
  - lora
---

# alert-router: pick the first Grafana tool call for a firing alert

A LoRA adapter for **Qwen 3.5 2B** that reads a firing Prometheus/Grafana alert and returns the first
[mcp-grafana](https://github.com/grafana/mcp-grafana) tool an on-call engineer or an agent should call,
with arguments built from the alert itself:

```json
{"tool": "query_loki_logs",
 "args": {"logql": "{namespace=\"monitoring\", pod=\"kafka-2\", container=\"alertmanager\"} |~ \"(?i)(error|fail|reload)\""},
 "next": ["query_prometheus", "alerting_rules_read"],
 "why": "The reason a config reload failed is in Alertmanager's logs."}
```

It chooses among seven tools: `query_prometheus`, `query_loki_logs`, `search_tempo_traces`, `query_pyroscope`,
`check_datasources_health`, `alerting_rules_read`, `get_current_oncall_users`.

It was trained with Adaption's AutoScientist for the Adaptive Intelligence Challenge.

The weights are on [Hugging Face](https://huggingface.co/Nikshay1/alert-router-qwen3.5-2b) and [Kaggle](https://www.kaggle.com/models/nikshay0/alert-router-qwen3-5-2b). The code, data and predictions are on [GitHub](https://github.com/Nikshay1/alert-router).

## Results

Two test sets, neither used for training or for choosing the model.

**Held-out families (167 alerts).** 24 whole alert families, from the same public sources as the training data,
were held out so the model can't pass by memorising near-duplicates.

| model | valid JSON | tool accuracy | macro-F1 | query grounded in the alert |
|---|---|---|---|---|
| keyword rules | 1.000 | 0.778 | **0.691** | n/a |
| Qwen 3.5 2B, untuned | 0.976 | 0.581 | 0.131 | 0.853 |
| Qwen 3.5 2B, untuned + full labelling rubric in the prompt | 0.994 | 0.629 | 0.333 | 0.887 |
| **alert-router (this adapter)** | **1.000** | **0.838** | 0.617 | **0.961** |

**External alerts (66 alerts).** These are Grafana's own Loki, Tempo and Mimir mixin rules, written by a different
author. Every rule whose name appears in the training sources was removed, and so was every rule whose name matches
one there once its product prefix is stripped.

| model | valid JSON | tool accuracy | macro-F1 | query grounded in the alert |
|---|---|---|---|---|
| keyword rules | 1.000 | 0.621 | 0.330 | n/a |
| Qwen 3.5 2B, untuned | 0.970 | 0.424 | 0.171 | 0.797 |
| Qwen 3.5 2B, untuned + rubric | 1.000 | 0.591 | 0.241 | 0.852 |
| **alert-router (this adapter)** | 0.985 | **0.833** | **0.676** | **1.000** |

Gain in tool accuracy, with 95% bootstrap intervals (4,000 resamples):

- over the untuned model, held-out families: **+18.0 to +33.5 points**
- over keyword rules, external alerts: **+7.6 to +33.3 points**
- over keyword rules, held-out families: −2.4 to +14.4 points, which is not significant at this sample size

The keyword rules score 0.778 on alerts like the ones they were written against and 0.621 on new ones.
The adapter scores about 0.83 on both.

**Metrics.** Tool accuracy is the share of alerts where the first tool matches the label. Macro-F1 averages the
F1 of each tool, so always answering `query_prometheus` scores badly. Grounded is the share of the model's PromQL
and LogQL queries that use a metric name or label value from the alert in front of it.

**Read macro-F1 with care.** Some tools have 1 to 3 test alerts. `check_datasources_health` has 2,
`query_pyroscope` has 3, and the external set has 1 `search_tempo_traces` alert. One answer can move macro-F1 by
20 points. Tool accuracy and the intervals above are the steadier numbers.

## Data

- **Alerts.** 1,411 real alert rules from [awesome-prometheus-alerts](https://github.com/samber/awesome-prometheus-alerts)
  and [kube-prometheus](https://github.com/prometheus-operator/kube-prometheus), in 122 families. 107 have the
  official [runbook](https://github.com/prometheus-operator/runbooks) diagnosis attached for the labellers.
- **Rendering.** Each rule becomes a firing notification with concrete labels such as pod, instance and namespace.
  Label values match the rule's own matchers, and the value breaks the rule's threshold.
- **Labels.** Claude Sonnet and OpenAI gpt-6.2-sol each labelled every alert against [a written rubric](https://github.com/Nikshay1/alert-router/blob/main/prompts/rubric.md),
  without seeing each other's answers. They agreed on the first tool for 80.6% of alerts and for 85.7% of the
  external set. Test sets keep only alerts where both agreed. Training uses Claude's labels.
- **Rebalancing.** Only 16 of the 1,197 training rows were pyroscope alerts. Each training alert labelled with a
  rare tool was rendered 4 more times with fresh label values, and `make_variants.py` rewrote the queries in its
  answer to match. Logs alerts got one extra copy and metrics alerts none, for 2,184 training rows.

- **Licenses.** The code and the adapter are Apache-2.0. The data files keep the licenses of their sources: awesome-prometheus-alerts rules are CC BY 4.0, kube-prometheus rules and the runbooks are Apache-2.0, and the external test set comes from the Loki, Tempo and Mimir repositories, which are AGPL-3.0.

**We tested Adaption's augmentation and did not use it.** A 500-row same-domain augmentation run returned general
Q&A about finance, WordPress and password resets, with no alerts in it. The sample is kept in `runs/augment-probe/`.

## Training

The adapter was trained with Adaption AutoScientist using instruction tuning, with LoRA on all attention and MLP projections.

| run | data | epochs | lr | AutoScientist win rate | tool acc (held-out / external) |
|---|---|---|---|---|---|
| v1 | 1,197 rows | 2 | 2e-4 | 0.830 | 0.713 / – |
| v2 | 1,197 rows | 5 | 4e-4 | 0.878 | 0.796 / 0.803 |
| v3 | 2,184 rows (rebalanced) | 3 | 4e-4 | 0.887 | 0.820 / 0.818 |
| **v4** | 2,184 rows (rebalanced) | 5 | 4e-4 | **0.900** | **0.838 / 0.833** |

LoRA r=16, alpha=32, dropout 0, cosine schedule, warmup 0.05, weight decay 0.01, loss on the answer only.

**How v4 was chosen.** AutoScientist's own validation picked it, not our test sets. v4 had the lowest eval loss,
0.303 against 0.351 for v3, and the highest win rate. v3 and v4 are within noise of each other on our tests.

## Usage

Adaption trains Qwen 3.5 as its multimodal class, so the raw checkpoint's keys read
`model.language_model.layers.*`. This repo ships the adapter with keys renamed to `model.layers.*` by
`scripts/remap_adapter.py`, so it loads onto the plain text model:

```python
import json
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

tok = AutoTokenizer.from_pretrained("Qwen/Qwen3.5-2B")
model = AutoModelForCausalLM.from_pretrained("Qwen/Qwen3.5-2B", torch_dtype="auto", device_map="auto")
model = PeftModel.from_pretrained(model, "Nikshay1/alert-router-qwen3.5-2b")

system = (
    "You route Grafana alerts. Given a firing alert, reply with one JSON object: "
    '{"tool", "args", "next", "why"}. tool is one of query_prometheus, query_loki_logs, '
    "search_tempo_traces, query_pyroscope, check_datasources_health, alerting_rules_read, "
    "get_current_oncall_users."
)
alert = """[FIRING:1] KubePodCrashLooping
Labels: alertname=KubePodCrashLooping, severity=warning, namespace=payments, pod=api-7c9f8d6b5-x2kqp, container=api
Summary: Pod is crash looping.
Rule query: max_over_time(kube_pod_container_status_waiting_reason{reason="CrashLoopBackOff"}[5m]) >= 1"""

inputs = tok.apply_chat_template(
    [{"role": "user", "content": f"{system}\n\nAlert:\n{alert}"}],
    add_generation_prompt=True, enable_thinking=False, return_tensors="pt", return_dict=True,
).to(model.device)
out = model.generate(**inputs, max_new_tokens=256, do_sample=False)
print(json.loads(tok.decode(out[0, inputs["input_ids"].shape[1]:], skip_special_tokens=True)))
```

Every number above was measured with the base model loaded in 4-bit NF4 on a 4 GB laptop GPU.

## Limitations

- **Labels come from two frontier models, not from SREs.** They agree 80.6% of the time. On the 19.4% where they
  disagree, the right first step may be a judgement call, and those alerts are not in the test sets.
- **The most common error is sending a logs-first alert to Prometheus.** It does this for 6 of the 46 logs alerts in the held-out set.
- **Rare tools have very few test alerts**, so per-tool numbers for them are anecdotes, not measurements.
- **It picks a first step; it doesn't run it.** The queries are syntactically plausible and grounded in the alert,
  but they were not executed against a live Prometheus or Loki.
- Alerts come from public rule collections. Internal, custom alerts with unusual names may route worse.

## Reproduce

[The source repository](https://github.com/Nikshay1/alert-router) has every step, with the labels, test sets and predictions. Run these scripts from `scripts/` in order:

1. `extract_alerts.py` and `render_alerts.py` build the alerts.
2. `label.py` labels them with each model.
3. `build_splits.py` and `make_variants.py` build the test sets and the training rows.
4. `adaption_upload.py`, `adaption_train.py` and `adaption_wait.py` train on Adaption and download the adapter.
5. `remap_adapter.py` renames the adapter keys.
6. `predict_local.py` and `evaluate.py` score it.
