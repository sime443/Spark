# Replace a model or compare GPU requirements

Spark works with **By hand** alone. To use a different model that already speaks the chat completions format, follow [AI contributors](AGENTS-GUIDE.md#optional-direct-connections). The operator sets the endpoint, model and optional key in the host process. Changing the endpoint or model disables the old registration. Register the new destination and ask for fresh approval.

## Adapt a different inference protocol

The Python interfaces live in [providers.py](../hive/hiveapp/providers.py). The workspace still goes through `agent_work.act`. It checks the requester’s permission, the sponsor’s separate dispatch, both remote confirmations when applicable and the task version. A single person may hold both roles. Direct sends occupy one of two slots per process. The sponsor reviews a private draft before sharing.

For a new protocol, change the trusted host code in [agent_transport.py](../hive/hiveapp/agent_transport.py). The adapter runs with the operator’s privileges. Review its source and data handling before use.

1. Implement `InferenceProvider` with an `InferenceCapabilities` value and a `propose(request)` method that returns plain text or `None`. Put only the approved question, optional excerpt and fixed instructions on the wire. The request also carries an output token limit.
2. Bind the implementation in `_bind_provider(route)`. Use the verified destination and keep the adapter free of retries, fallbacks and tool execution. Keep secrets, unapproved context and provider diagnostics out of replies and logs. If a change affects where data goes, retire affected registrations and get fresh consent.
3. Keep the supervised call through `complete`. It rechecks the route against current local configuration before binding and discards a reply containing the route key. The lower-level `propose_once` helper performs no member authorisation. It requires an explicit provider, checks its limits before sending and rejects invalid text. A failure ends that attempt.

The built-in adapter uses a 45-second socket timeout and a 128 KiB response limit. Spark caps a question at 2,000 characters, an excerpt at 6,000, output at 1,500 requested tokens and a reply at 8,000 characters. An adapter with tighter limits must declare them. Spark rejects a mismatch without clipping the brief or choosing another destination. A local gateway can still forward a request. Check its behaviour with its operator.

## Compare declared GPU capacity offline

A team trying to fit two copies of a model needs enough memory **on each device**. This example compares descriptions provided by the caller.

```python
from hiveapp.providers import ComputeCapabilities, ComputeRequest, matching_compute

need = ComputeRequest(gpu_count=2, memory_gib_per_gpu=16, minutes=30)
machines = {
    "bench": ComputeCapabilities(gpu_count=4, memory_gib_per_gpu=8, max_minutes=60),
    "studio": ComputeCapabilities(gpu_count=2, memory_gib_per_gpu=24, max_minutes=45),
}
assert matching_compute(need, machines) == ("studio",)
assert matching_compute(need) == ()
```

Only the device count, per-device memory and duration are compared. A match says nothing about current availability, software compatibility, permission or cost. Spark has no GPU discovery, purchase, reservation or job execution path here. The descriptions stay in the caller’s memory.

## Check without a provider

From `hive` with the Spark environment active, run the following command.

```sh
python manage.py test hiveapp.test_providers hiveapp.test_agent_transport hiveapp.test_agent_work --settings=hiveapp.testing --noinput
```

The tests use temporary records, an [offline adapter](../hive/hiveapp/test_providers.py) and mocked connections. They do not establish compatibility with any particular service or GPU.
