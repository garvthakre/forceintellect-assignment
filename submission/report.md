---
candidate_name: "Garv Thakre"
github_repo: "https://github.com/garvthakre/forceintellect-assignment"
llm_models: ["none"]
embedding_model: "none"
retrieval: "Local identifier-first and weighted-keyword retrieval, top 5"
storage: ["JSON files", "text module notes"]
extensions_built: ["better_testing", "safety"]
avg_cost_usd_per_ticket: 0.0
p95_latency_seconds: 0.04
---

# Report

## 1. Summary

I build a local ERP support-ticket assistant. It reads JSONL tickets,checks them,finds related past tickets, module notes and then writes a structure prediction. I kept the rules deterministic on purpose, so same ticket give same output without API cost. I also made the app control who can see developer fixes, depending on the role and main weakness is that keyword retrieval can pick a related source and still give advice that ignores important constraint in new ticket

## 2. Architecture

```mermaid
flowchart LR
  A[Ticket JSONL] --> B[Validate input and pipeline]
  C[Past tickets JSON and module notes] --> D[Local retrieval]
  B --> E[Analysis]
  D --> E
  E --> F[Prediction JSONL]
  F --> G[View command]
  G --> H[Access-control filtering]
  I[Practice tickets] --> J[Evaluation]
  E --> J
  J --> K[metrics.json]
```

1. Here is how T-20009 moves through it. `predict` validates the ticket, and its procurement terms and `PRC-GR-055` go into retrieval.
2. Retrieval returns the past ticket T-10009 and `MOD-PROCUREMENT`.
3. The analysis step classifies the ticket as procurement, writes a direct prediction, and cites those two sources.
4. The prediction is written out as JSONL, and `view` only shows the fields that the requested role is allowed to see.

I stayed fully local because the knowledge base I was given is small. A persistent index or a remote model felt like too much for this size of data.

## 3. How it decides

- **R1:** Regular support tickets are treated as solvable. Requests for training, quotations, new features, integrations, reports and hardware are matched by regular-expression rules and sent to manual handling. Their output gets `visibility: manual` and no solution.
- **R2:** The assistant flags anything the ticket itself says is missing, like a sample or example, a clock file, a processing status, an active customer list or a workshop scope. It also flags very short tickets that have fewer than four meaningful terms. For both cases it lists what is missing and suggests a rewrite.
- **R4:** A ticket is sent to the technical team when a relevant past ticket was resolved by a developer. The public response only says that technical investigation is needed, and I store the developer steps separately.
- **R5:** `build_view` does not trust anything written in the ticket text. It only releases `technical_solution` when the role is `developer`, both CLI user values are non-empty strings, and `user == assigned_to`. Clients get an escalation message, and support staff, functional staff and other developers get a restricted-status message. To be clear, this is filtering inside the application and not real identity authentication, because whoever runs the CLI supplies those values.

## 4. Finding the right sources

The knowledge base is `past_tickets.json` and five module notes. I reject `practice_tickets.json` as an index source on purpose. Retrieval first extracts error codes and configuration keys, and exact matches rank higher than weighted keyword overlap. Then it merges that result with a module-specific retrieval and keeps up to five results. A module note is only included if its module and relevance pass the filters. Citations are built from the sources that were actually loaded, so the system cannot invent an ID. This is simple and works fine for local data, but I saw that a source can be textually related and still not support the right answer. T-20009 is the example: it cited T-10009 and then went against the request not to change the order.

## 5. Techniques and why

| Technique | Simpler option | Why I chose it | Evidence |
|---|---|---|---|
| Deterministic local analysis | Hosted LLM | Results are reproducible, with no API key and no per-ticket charge | `avg_cost_usd_per_ticket` is 0.0 |
| Identifier-first, weighted-keyword retrieval | Plain word matching | Error and configuration identifiers are strong signals in support tickets | `tests/test_retrieval.py`; T-20002 matches `INV-SER-014` |
| Citations from retrieved sources | Generated citation IDs | Every citation traces back to something that was actually loaded | `test_retrieval.py` |
| Code-enforced restricted view | Instruction-only secrecy | Stops public fields from leaking technical fix steps | `tests/test_access_control.py` |
| Per-record fallback and metric tests | Stop on first bad record/manual scores | Invalid lines still produce safe output, and evaluation can be repeated | `test_pipeline.py`, `test_evaluation.py` |

## 6. Results

| Metric | Value on practice_tickets |
|---|---|
| solvability_accuracy | 1.0 |
| clarity_f1 | 1.0 |
| technical_routing_f1 | 1.0 |
| citation_hit_rate | 1.0 |
| avg_cost_usd_per_ticket | 0.0 |

I also used these 20 practice tickets while developing, so these scores do not show that the system generalises. The metrics only check required labels, citation hits and cost. They say nothing about whether the advice is actually helpful.

- **T-20001:** The ticket said no sample was available, but the prediction still suggested a bank-upload cause and a configuration change. It should have asked for the sample first or sent the case for review.
- **T-20007:** The inventory note was cited, but the output gave generic receiving and delivery advice. It should have told the user not to change the use-by date and to follow the disposal or return procedures.
- **T-20009:** The ticket clearly said not to change the agreed order, but the prediction advised amending its quantity. The logic needs to find and check stated constraints before it returns advice copied from a past ticket.

## 7. Limitations and next steps

Deterministic rules and weighted keywords cannot understand every kind of context. T-20009 shows that a strong retrieval match can still conflict with a constraint the user stated, and T-20001 shows that a retrieved answer can sound confident when evidence is missing. Next, I would add explicit constraint checks, and make the system escalate or ask focused questions when important evidence isn't there.

The evaluation covers only 20 practice tickets that I used during development, so perfect label and citation scores do not prove answer quality or generalisation. I would test on  separate unseen set and have people review how useful the solutions are. The viewer filters application output, but its CLI user and assignee values are not trusted authentication, so a real deployment would need an authenticated identity and assignment service. On this local machine, 400 prediction calls measured a p95 latency of 0.043080 seconds.