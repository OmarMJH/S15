# Migrar S15 a un VPS

En WSL, los jobs y las alertas solo corren con WSL abierto (PLAN.md 6.3). En un VPS corren siempre a su hora, y la app se abre desde la PC o el celular. Cuesta unos US$5–10 al mes. Sigue siendo una app de un solo usuario sin exposición a internet: se entra por [Tailscale](https://tailscale.com), una red privada entre tus dispositivos (gratis para uso personal).

Este procedimiento se probó en local el 2026-12-07 con un proyecto de Docker Compose aislado, como un servidor nuevo: restaurar un respaldo real, `make up`, migraciones y la actualización completa de la lista. Las cifras de abajo salen de esa prueba. Los pasos de Tailscale, ufw y el proveedor del VPS no se pudieron probar sin un servidor.

## 1. Elegir el servidor

| | Recomendado | Por qué |
|---|---|---|
| Sistema | Ubuntu 24.04 LTS, x86_64 (amd64) | Es lo probado. En ARM (arm64), más barato en algunos proveedores, las dependencias tienen paquetes, pero la imagen no se ha construido ahí. |
| Memoria | 2 GB | Medido: 620 MiB entre los tres contenedores en el momento de más carga (base 208, worker 296 y API 124 MiB) y unos 490 MiB en reposo, más lo del sistema y Docker. Con 1 GB funciona con swap (abajo), pero queda justo, y construir la imagen en el servidor la necesita. |
| CPU | 1–2 vCPU | Una actualización completa de la lista (12 tickers, 338 estados point-in-time y 3,475 titulares por calificar) tardó 50 s. |
| Disco | 20 GB | Imagen de 1.4 GB, base de 174 MB (390 MB en disco), modelo de sentimiento de 83 MB y 8 respaldos de ~40 MB. |

Con 1 GB de RAM, agrega 2 GB de swap:

```bash
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

## 2. Preparar el servidor

Entra por SSH con el usuario que te da el proveedor (en Ubuntu suele ser `ubuntu`, con uid 1000) y corre:

```bash
sudo apt update && sudo apt upgrade -y
curl -fsSL https://get.docker.com | sudo sh          # Docker Engine y Compose; arranca con el sistema
sudo usermod -aG docker "$USER"                       # vuelve a entrar por SSH para que aplique
sudo apt install -y make git rsync
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up --ssh                               # abre el enlace que imprime y entra con tu cuenta
```

En [la consola de Tailscale](https://login.tailscale.com/admin/machines) aparece el servidor con su nombre, por ejemplo `s15-vps.tail1234.ts.net`. Instala Tailscale también en tu PC (Windows) y en el celular, con la misma cuenta.

Cuando ya puedas entrar con `ssh <usuario>@s15-vps` **por Tailscale**, cierra todo lo demás:

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow in on tailscale0
sudo ufw enable
```

Si activas ufw estando conectado por la IP pública, pierdes la conexión. Si te pasa, entra por la consola web del proveedor y corre `sudo ufw disable`.

Docker publica sus puertos por fuera de ufw. Por eso `docker-compose.yml` publica la app y la base solo en `127.0.0.1`: no cambies esos puertos a `0.0.0.0`.

## 3. Llevar la app y los datos

En el servidor:

```bash
git clone https://github.com/<usuario>/S15.git ~/S15
sudo install -d -o 1000 -g 1000 /srv/s15-respaldos   # copia de los respaldos semanales
```

En la PC (WSL), copia el `.env` y un respaldo recién hecho:

```bash
cd ~/projects/S15
make backup                                           # imprime el nombre del archivo
scp .env <usuario>@s15-vps:S15/.env
scp backups/s15-AAAAMMDD-HHMMSS.dump <usuario>@s15-vps:S15/backups/
```

En el servidor, ajusta dos variables de `~/S15/.env`:

```bash
ALLOWED_HOSTS=s15-vps.tail1234.ts.net                 # el nombre de Tailscale del servidor
BACKUP_COPY_DIR=/srv/s15-respaldos
```

Restaura y arranca:

```bash
cd ~/S15
mkdir -p backups
docker compose up -d --wait db                        # primero solo la base
make restore FILE=backups/s15-AAAAMMDD-HHMMSS.dump
make up                                               # construye, aplica migraciones y arranca api y worker
make ps                                               # db y api "healthy", worker "running"
curl -s localhost:8000/api/health                     # {"status":"ok","database":"ok",...}
```

En la prueba, restaurar tardó 4 s y `make up`, 25 s con la imagen ya construida. En un servidor nuevo, la primera construcción tarda varios minutos (compila el frontend e instala las dependencias). La primera vez que hay titulares nuevos, el worker descarga el modelo de sentimiento (83 MB, unos segundos).

## 4. Abrir la app

```bash
sudo tailscale serve --bg 8000
```

La app queda en `https://s15-vps.tail1234.ts.net`, con HTTPS, solo para los dispositivos de tu cuenta de Tailscale. `tailscale serve` se recuerda después de reiniciar. Si el navegador muestra «Invalid host header», el nombre no está en `ALLOWED_HOSTS`: corrígelo y corre `make up`.

## 5. Apagar la copia de WSL

En la PC:

```bash
make down
```

Si las dos copias corren a la vez, cada job se hace dos veces (el doble de llamadas a las APIs) y las alertas de Telegram llegan repetidas. Los datos de WSL se quedan en su volumen por si quieres volver.

## 6. Respaldos fuera del servidor

El job `mantenimiento` sigue respaldando cada domingo a las 03:00 (Nueva York) en el volumen `backups` y en `/srv/s15-respaldos`, ambos dentro del servidor. Para tener una copia fuera, tráelos a la PC al menos una vez al mes:

```bash
rsync -av <usuario>@s15-vps:/srv/s15-respaldos/ /mnt/c/Users/<usuario>/Documents/S15-DATA/
```

Si el proveedor ofrece respaldos automáticos del servidor (snapshots), son una segunda capa barata.

## 7. Operación

- **Actualizar la app:** `cd ~/S15 && git pull && make up`.
- **Logs:** `make logs`. Docker los rota por tamaño.
- **Reinicios del servidor:** Docker arranca con el sistema y levanta los contenedores (`restart: unless-stopped`). Ubuntu instala las actualizaciones de seguridad solo; para las que piden reiniciar, `sudo reboot` cuando convenga. Si el servidor estuvo apagado a la hora de un job, el worker lo recupera al volver, igual que en WSL.
- **Zona horaria:** los jobs usan `JOBS_TIMEZONE` (Nueva York), sin importar la del servidor.

## 8. Volver a WSL

En el servidor, `make backup` y `make down`. Después, en la PC:

```bash
scp <usuario>@s15-vps:S15/backups/s15-AAAAMMDD-HHMMSS.dump backups/
docker compose up -d --wait db
make restore FILE=backups/s15-AAAAMMDD-HHMMSS.dump
make up
```

Antes de borrar el servidor, quítalo de tu cuenta en la consola de Tailscale.
