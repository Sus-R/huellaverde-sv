#!/bin/bash
# Configura una instancia EC2 (Amazon Linux 2023) para servir Huella Verde SV.
# Lo ejecuta el user-data del Launch Template al arrancar. Requiere /etc/huellaverde.env.
set -euxo pipefail

APP_DIR=/opt/huellaverde
SRC=$APP_DIR/src
VENV=$APP_DIR/venv

id huellaverde &>/dev/null || useradd --system --home $APP_DIR --shell /sbin/nologin huellaverde

# 1. Entorno de Python y dependencias
python3.11 -m venv $VENV
$VENV/bin/pip install --upgrade pip wheel
$VENV/bin/pip install -r $SRC/app/requirements.txt

# 2. Archivos estáticos: la CDN (jsDelivr) apunta al commit exacto que se desplegó
COMMIT=$(git -C $SRC rev-parse HEAD)
sed -i "s/{COMMIT}/$COMMIT/" /etc/huellaverde.env
set +x  # no imprimir secretos en el log
set -a; source /etc/huellaverde.env; set +a
set -x
cd $SRC/app
$VENV/bin/python manage.py collectstatic --noinput

# 3. Migraciones + datos demo (con candado: si arrancan 2 instancias a la vez, solo una migra)
$VENV/bin/python manage.py bootstrap

chown -R huellaverde:huellaverde $APP_DIR

# 4. Gunicorn como servicio (se reinicia solo si falla)
cp $SRC/deploy/gunicorn.service /etc/systemd/system/huellaverde.service
# 5. Nginx como proxy inverso en el puerto 80 (el ALB habla con él)
cp $SRC/deploy/nginx.conf /etc/nginx/conf.d/huellaverde.conf
rm -f /etc/nginx/conf.d/default.conf

systemctl daemon-reload
systemctl enable --now huellaverde
systemctl enable nginx
systemctl restart nginx

# 6. Prueba local
sleep 3
curl -fsS http://127.0.0.1/api/v1/health/ && echo "Huella Verde SV lista"
