# Guía rápida para habilitar S3 en Audio Summarizer

Esta guía cubre los pasos para crear tu cuenta/bucket en AWS, generar las
credenciales necesarias, configurar el backend y verificar la información que
se guarda en la base de datos (`recordings`).

---

## 1. Crear cuenta y acceder a la consola (AWS Console)

1. Ve a <https://aws.amazon.com> y registra una cuenta (o inicia sesión).
2. Completa el proceso de verificación (método de pago + teléfono).
3. Una vez aprobado, entra a la **Consola de administración de AWS**.

> Si tu organización ya usa AWS Organizations, solicita un usuario IAM
> existente o un rol temporal en lugar de crear una cuenta nueva.

---

## 2. Crear un bucket de S3

1. Desde la consola, busca “S3” y abre el servicio.
2. Clic en **Create bucket**:
   - Nombre: `meetings-summarizer-recordings` *(puedes cambiarlo, debe ser
     único globalmente)*.
   - Región: la misma que usarás en el backend (`AWS_REGION`).
3. Opcional: habilita **Versioning** y **Default encryption** si tu política lo
   requiere.
4. Termina con **Create bucket**.

---

## 3. Crear usuario/rol IAM y credenciales (API Keys)

### Opción A: Usuario IAM con Access Keys

1. Abre **IAM** → **Users** → **Create user**.
2. Asigna un nombre (ej: `summarizer-uploader`).
3. Marca **Provide user access to the console** sólo si necesitas ingresar;
   para uso programático basta con Access Keys.
4. Adjunta una política nueva o existente con permisos mínimos:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "s3:PutObject",
        "s3:GetObject",
        "s3:DeleteObject"
      ],
      "Resource": [
        "arn:aws:s3:::meetings-summarizer-recordings/*"
      ]
    },
    {
      "Effect": "Allow",
      "Action": "s3:ListBucket",
      "Resource": "arn:aws:s3:::meetings-summarizer-recordings"
    }
  ]
}
```

5. Crea el usuario y descarga el `.csv` con `Access key ID` + `Secret access key`.

### Opción B: Rol IAM (EC2/ECS/Lambda)

1. En IAM → **Roles** → **Create role**.
2. Selecciona el servicio que asumirá el rol (ej. EC2).
3. Adjunta la misma política anterior.
4. Al lanzar la instancia, selecciona este rol; no necesitarás Access Keys en
   `.env`, AWS las inyecta automáticamente.

---

## 4. Configurar variables en `backend/.env`

```
# Credenciales
AWS_ACCESS_KEY_ID=AKIA...
AWS_SECRET_ACCESS_KEY=wJalrX...
AWS_REGION=us-east-1
AWS_SESSION_TOKEN=opcional_si_es_temp

# Bucket y prefijo
S3_BUCKET_RECORDINGS=meetings-summarizer-recordings
S3_RECORDINGS_PREFIX=recordings
S3_ENDPOINT_URL=deja_vacío_para_S3
```

> Si usas rol IAM (Opción B), puedes omitir `AWS_ACCESS_KEY_ID` /
> `AWS_SECRET_ACCESS_KEY` y `AWS_SESSION_TOKEN`.

---

## 5. Probar la subida

1. Instala dependencias (`pip install -r requirements.txt`) para obtener `boto3`.
2. Ejecuta `python app.py`.
3. Desde el frontend o Postman, invoca `POST /api/upload` con un archivo de
   audio y el `FormData`:
   - `audio`: archivo.
   - `user_id`: ID de usuario existente para guardar metadata en la tabla
     `recordings`.
4. Debes recibir una respuesta como:

```json
{
  "success": true,
  "file_id": "recordings/20251125_153012_abcd1234.wav",
  "recording_id": 123,
  "storage_backend": "s3",
  "s3_uri": "s3://meetings-summarizer-recordings/recordings/..."
}
```

En la consola de S3 verás el archivo bajo el prefijo definido.

---

## 6. Observar la tabla `recordings`

### Si usas Supabase/PostgreSQL

1. Abre tu consola de SQL (Supabase Dashboard, psql, DBeaver, etc.).
2. Ejecuta:

```sql
SELECT id, user_id, filename, file_path, status, upload_date
FROM recordings
ORDER BY upload_date DESC
LIMIT 20;
```

3. El campo `file_path` almacena `s3://...` cuando la subida fue exitosa.
4. `status` cambiará a `processing`, `processed` o `failed_processing` según
   cómo avanza `/api/process` o `/api/process-with-agent`.

---

## 7. Verificar descargas y URL firmadas

1. Usa `GET /api/recordings/<id>/download-url` para obtener un enlace temporal
   (por defecto 5 minutos) con `url` y `backend`.
2. Para objetos locales, la respuesta será la URL pública de `/uploads`.
3. Para objetos en S3, la respuesta incluye una URL firmada (`backend: "s3"`).

---

## 8. Limpieza

- El endpoint `DELETE` que uses para borrar una grabación debe llamar a
  `recording_service.delete_recording_file`. Ya está preparado para eliminar
  tanto archivos locales como objetos en S3.
- Considera configurar políticas de ciclo de vida en S3 (por ejemplo, mover
  objetos antiguos a Glacier o borrarlos después de N días).

---