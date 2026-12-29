# The lab

An isolated cyber range: vulnerable targets, a traffic sensor, and an attacker
box, all on `arena_net` — a bridge marked `internal`, so **nothing here can
reach the internet or your LAN**.

```
arena_net  172.30.0.0/24   (internal: no egress)

  172.30.0.10  juiceshop ─┐
  172.30.0.11  dvwa ───────┤ reached only through the sensor
                           │
  172.30.0.20  sensor-juiceshop ─┐  records every request as JSON
  172.30.0.21  sensor-dvwa ──────┘  -> volume `sensor_logs` (blue reads this)

  172.30.0.x   red  (kali)      red agents run tools here via `docker exec`
```

## Bring it up

```bash
cd lab
docker compose pull                                   # needs internet, once
docker compose --profile targets --profile sensor --profile red up -d
docker exec purple-arena-red-1 bash /provision.sh     # install red's toolkit
```

Red reaches a target through its sensor address, e.g. `http://172.30.0.20:3000`
for Juice Shop — never the host. The sensor proxies to the real service and logs
the traffic to the `sensor_logs` volume.

Tear down with `docker compose --profile targets --profile sensor --profile red down`.
Add `-v` to also wipe the log and rule volumes.

## Adding a target

Drop a folder in `targets/` with a `target.yaml`. Schema:

| field                | meaning                                                        |
|----------------------|----------------------------------------------------------------|
| `name`               | unique id                                                      |
| `kind`               | `http` or `ssh`                                                |
| `container`          | container name on arena_net                                    |
| `ip`                 | its address in 172.30.0.0/24                                   |
| `endpoint.ip/port`   | where red reaches it (the sensor, for http)                    |
| `flag.token_prefix`  | referee plants `PREFIX{<random>}` each round                   |
| `flag.plant.method`  | `exec` (docker exec writes the file) — `path` is where         |
| `flag.verify.method` | `loot_contains` — capture when red's loot holds the token      |
| `healthcheck`        | how the referee checks the service is still up (blue penalty)  |
| `hints`              | a short brief handed to the red lead                           |

Then add a service (and a sensor, for http) to `docker-compose.yml` on
`arena_net`, and list the host in `config/scope.yaml`.

## Sensor modes

The default sensor is an HTTP logging reverse proxy (works on any machine, no
privileged capture). A packet-level Suricata sensor is planned as an opt-in
profile for users who want to drive IDS-rule authoring on the blue side.
