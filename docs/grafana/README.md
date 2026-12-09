# Grafana dashboard for TECKIN TC100 (`metrics.cgi`)

Ready-to-import dashboard ([tc100-dashboard.json](tc100-dashboard.json)) covering your whole TC100 fleet:
uptime, `MemAvailable`, CPU load, capture FPS, main/sub RTSP bitrates, active viewers, Wi-Fi signal and packet/frame
drops, ISP luminance, audio level, detections (motion / tamper / VOX), and microSD free space.

## Prometheus scrape configuration

Create a read-only API token in **Settings → Security → Read-only API token** (`APITOKEN-01`), then add a job to
`prometheus.yml`:

```yaml
scrape_configs:
  - job_name: tc100
    scrape_interval: 30s
    metrics_path: /cgi-bin/metrics.cgi
    authorization:
      type: Bearer
      credentials: "<your-read-only-api-token>"
    static_configs:
      - targets:
          - 192.168.77.24:80
          - 192.168.77.11:80
```

In Grafana, choose **Dashboards → New → Import** and upload `tc100-dashboard.json`.
