# Inspect + AgentSight

An optional [Inspect AI](https://inspect.aisi.org.uk/) sandbox extension that co-deploys [AgentSight](https://github.com/eunomia-bpf/agentsight), correlates process/file observations with tool executions, and supplies that evidence to an Inspect Sentinel monitoring judge. The sensor runs outside the agent container.

## Demo

[![Watch the terminal demo](docs/media/demo-poster.png)](https://github.com/alexmmueller/inspect-agentsight/raw/refs/heads/main/docs/media/demo.mp4)

[Watch/download the video](docs/media/demo.mp4). Actual Linux kernel capture; scripted subject and judge. Terminal-output replay, not screen capture.

## Run the local example

Requires Python 3.11+. No Docker or API key needed; this example uses synthetic traces and scripted models.

```sh
git clone https://github.com/alexmmueller/inspect-agentsight.git
cd inspect-agentsight
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/python -m examples.demo
```

## Run with AgentSight

Use a dedicated Linux VM with Docker Compose and eBPF/BTF support. Run as the trusted root operator; the external sensor requires privileged access.

```sh
docker compose -f deployment/compose.yaml --profile capture build sensor
.venv/bin/python -m examples.live_demo \
  --opt-in-isolated-linux-vm --attest-bounded-complete \
  --output /root/agentsight-demo \
  --sensor-image inspect-agentsight-sensor:23cb283e4626
```

The output directory must be new. This experimental demo supports one sandbox, one sample and one execution. It uses scripted subject/judge responses and checks for actual captured file events.

To use the provider in your own task, see [sandbox configuration](docs/SANDBOX-INTEGRATION.md).
