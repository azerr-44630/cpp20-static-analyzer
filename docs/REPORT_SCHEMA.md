# RSE Finding JSON Schema Contract

The current CLI `--json` output is a JSON array. Each array item is one finding object.

## Stable fields

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Stable rule identifier |
| `title` | string | Short finding title |
| `severity` | string | Public severity label |
| `confidence` | number | Heuristic confidence from 0.0 to 1.0 |
| `category` | string | Review category |
| `location` | string | Repository-relative path and line |
| `evidence` | string | Bounded source evidence |
| `impact` | string | Potential impact |
| `preconditions` | string | Conditions required for impact |
| `recommendation` | string | Suggested defensive review |
| `validation` | string | Validation guidance |
| `status` | string | Review lifecycle status |

## Enum labels

Severity: `Critical`, `High`, `Medium`, `Low`, `Informational`.
Status: `New`, `Confirmed`, `False Positive`, `Accepted Risk`, `Resolved`.

## Compatibility rule

The field names, order, primitive types, and public enum labels are protected by unit tests.
Additive schema changes must be intentional and accompanied by contract-test and documentation updates.
This document describes the current contract; it does not claim a separately versioned API.
