# Local AI vision for Home Assistant (no cloud)

Turn "motion detected" into "a person is at the front door" with a vision model that runs on your own network. The camera
only sends its picture to your Home Assistant (MQTT) or to a receiver you choose (webhook); nothing leaves your network
unless you pick a cloud provider.

## 1. On the camera
1. **Best shot:** Settings -> Events -> motion detection -> "Best-shot selection" (`motion_best_shot=1` in `motion.conf`):
   on motion the camera takes 3 quick pictures and keeps the sharpest.
2. **Picture to Home Assistant (recommended path):** in `mqtt.conf` set `MQTT_ENABLE=1`, the broker, and
   `MQTT_SNAPSHOT_ON_EVENT=1`. On every motion the best shot is published to `<root>/snapshot/image`, which Home Assistant
   shows as the camera entity "<name> Live" (MQTT discovery). Without best shot the camera publishes a fresh picture.
   No webhook is needed for Home Assistant.
3. **Webhook with the picture (Node-RED, n8n, your own receiver):** in `notify.conf` set `WEBHOOK_ENABLE=1`,
   `WEBHOOK_URL=http(s)://...` and `WEBHOOK_ATTACH_IMAGE=1`. The camera then sends `multipart/form-data` with the fields
   `hostname`, `event`, `message`, `timestamp` and the file part `image` (JPEG, the best shot). With
   `WEBHOOK_ATTACH_IMAGE=0` (default) it sends the JSON body without a picture. The same cooldown (`NOTIFY_COOLDOWN_SECONDS`)
   and event filter (`NOTIFY_EVENTS`) as the other alerts apply. Home Assistant's own webhook trigger cannot read a
   file part, so use the MQTT path above for Home Assistant.
   With `NOTIFY_CLIP=1` (Settings -> Alerts, roadmap 3.5.0 R3) a motion alert is followed, about 5 s later, by a second
   POST of the same form with the file part `clip` (`video/mp4`, 4 s of the 640x360 sub stream, under 2 MB) instead of
   `image`; at most one every `NOTIFY_CLIP_MIN_S` seconds (60 at least).

## 2. In Home Assistant
1. Install the **LLM Vision** custom integration (HACS) and add a provider. **Ollama** on a machine of your network with a
   vision model (for example `llava` or `llama3.2-vision`) keeps every picture local.
2. Import the blueprint: copy `docs/ha/tc100-ai-vision.yaml` to `config/blueprints/automation/tc100/` (or use
   Settings -> Automations -> Blueprints -> Import with the raw file address), then create an automation from it.
3. Pick the camera's **Motion** binary sensor, its **Live** camera entity, the provider and model, the notify action
   (for example `notify.mobile_app_my_phone`), and adjust the question. The automation waits a few seconds for the best
   shot, asks the model, and sends the description with the picture.

## Privacy
- A cloud provider (OpenAI, Google, Anthropic...) receives every analysed picture of your home: choose Ollama (or another
  local server) if that matters. The camera sends nothing outside your network on its own.
- No password or token is stored in the blueprint; the provider key stays in Home Assistant.
- A vision model can be wrong: do not use its text for security decisions without looking at the picture.
