# Configuración CORS para S3 Bucket

## Problema
El reproductor de audio en el modal de recordings necesita acceder a archivos almacenados en S3, pero el bucket no tiene configuración CORS, lo que causa errores de CORS en el navegador.

## Solución: Configurar CORS en el Bucket S3

### Opción 1: Configurar desde AWS Console

1. **Ir a AWS S3 Console**
   - Abre https://s3.console.aws.amazon.com/
   - Selecciona el bucket `meetings-summarizer-recordings`

2. **Configurar CORS**
   - Ve a la pestaña "Permissions" (Permisos)
   - Scroll hasta "Cross-origin resource sharing (CORS)"
   - Click en "Edit"

3. **Agregar la siguiente configuración CORS:**

```json
[
    {
        "AllowedHeaders": [
            "*"
        ],
        "AllowedMethods": [
            "GET",
            "HEAD"
        ],
        "AllowedOrigins": [
            "http://localhost:5000",
            "http://localhost:3000",
            "https://yourdomain.com"
        ],
        "ExposeHeaders": [
            "Content-Length",
            "Content-Type",
            "ETag"
        ],
        "MaxAgeSeconds": 3000
    }
]
```

4. **Guardar los cambios**

### Opción 2: Configurar usando AWS CLI

```bash
# Crear archivo cors.json con la configuración
cat > cors.json << 'EOF'
[
    {
        "AllowedHeaders": ["*"],
        "AllowedMethods": ["GET", "HEAD"],
        "AllowedOrigins": ["http://localhost:5000", "http://localhost:3000"],
        "ExposeHeaders": ["Content-Length", "Content-Type", "ETag"],
        "MaxAgeSeconds": 3000
    }
]
EOF

# Aplicar la configuración CORS al bucket
aws s3api put-bucket-cors --bucket meetings-summarizer-recordings --cors-configuration file://cors.json
```

### Opción 3: Configurar usando Boto3 (Python)

```python
import boto3
import json

s3_client = boto3.client('s3')

cors_configuration = {
    'CORSRules': [
        {
            'AllowedHeaders': ['*'],
            'AllowedMethods': ['GET', 'HEAD'],
            'AllowedOrigins': ['http://localhost:5000', 'http://localhost:3000'],
            'ExposeHeaders': ['Content-Length', 'Content-Type', 'ETag'],
            'MaxAgeSeconds': 3000
        }
    ]
}

s3_client.put_bucket_cors(
    Bucket='meetings-summarizer-recordings',
    CORSConfiguration=cors_configuration
)

print("CORS configurado exitosamente")
```

## Verificación

Después de configurar CORS, verifica que funcione:

1. Recarga la página de recordings
2. Abre un recording
3. El reproductor de audio debería cargar correctamente
4. Verifica en la consola del navegador que no haya errores de CORS

## Notas Importantes

- **AllowedOrigins**: Actualiza esta lista con todos los dominios desde donde se accederá a la aplicación en producción
- **MaxAgeSeconds**: Define cuánto tiempo el navegador cachea la respuesta preflight CORS (3000 = 50 minutos)
- Si usas un dominio personalizado en producción, agrégalo a `AllowedOrigins`

## Problema 404 en S3

Si después de configurar CORS sigues viendo errores 404, verifica:

1. **El archivo existe en S3:**
   ```bash
   aws s3 ls s3://meetings-summarizer-recordings/recordings/
   ```

2. **Las credenciales AWS tienen permisos de lectura:**
   ```bash
   aws s3 cp s3://meetings-summarizer-recordings/recordings/nombre-archivo.flac /tmp/test.flac
   ```

3. **El path en la base de datos es correcto:**
   - Formato esperado: `s3://meetings-summarizer-recordings/recordings/archivo.flac`
   - El código extrae automáticamente `recordings/archivo.flac`


