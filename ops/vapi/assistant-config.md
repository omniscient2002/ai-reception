# Vapi Assistant Config & Quirks

## Troubleshooting

| Symptom | Likely cause / action |
|---|---|
| 401s in Vapi dashboard logs | Bearer token config mismatch. |
| Tool calls not arriving | `serverMessages` missing `tool-calls`. |
| LLM books without hold token | Schema missing token. |
| Wrong dates ("kal" off by one) | Check `policy_date_ist` injection. |
| Webhook timeouts | Router budget logs. |
