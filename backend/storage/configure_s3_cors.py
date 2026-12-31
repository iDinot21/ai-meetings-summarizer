"""
Script para configurar CORS en el bucket S3 de grabaciones
Ejecutar: python configure_s3_cors.py
"""

import os
import sys
import boto3
from botocore.exceptions import ClientError

# Cargar variables de entorno
try:
    from dotenv import load_dotenv
    backend_env_path = os.path.join(os.path.dirname(__file__), '..', '.env')
    if os.path.exists(backend_env_path):
        load_dotenv(backend_env_path)
        print(f"Variables de entorno cargadas desde: {backend_env_path}")
except ImportError:
    print("dotenv no instalado, usando variables de entorno del sistema")

def configure_cors():
    """Configura CORS en el bucket S3"""
    
    # Obtener nombre del bucket
    bucket_name = os.getenv("S3_BUCKET_RECORDINGS")
    
    if not bucket_name:
        print("ERROR: S3_BUCKET_RECORDINGS no está configurado en las variables de entorno")
        print("Por favor configura S3_BUCKET_RECORDINGS en backend/.env")
        sys.exit(1)
    
    print(f"\nConfigurando CORS para el bucket: {bucket_name}")
    
    # Crear cliente S3
    try:
        session_kwargs = {}
        region = os.getenv("AWS_REGION")
        if region:
            session_kwargs["region_name"] = region
            print(f"Región AWS: {region}")
        
        s3_client = boto3.client(
            's3',
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
            aws_session_token=os.getenv("AWS_SESSION_TOKEN"),
            endpoint_url=os.getenv("S3_ENDPOINT_URL"),
            **session_kwargs
        )
        
        print("Cliente S3 creado exitosamente")
        
    except Exception as e:
        print(f"ERROR al crear cliente S3: {e}")
        print("\nVerifica que las siguientes variables estén configuradas:")
        print("  - AWS_ACCESS_KEY_ID")
        print("  - AWS_SECRET_ACCESS_KEY")
        print("  - AWS_REGION (opcional)")
        sys.exit(1)
    
    # Definir configuración CORS
    cors_configuration = {
        'CORSRules': [
            {
                'AllowedHeaders': ['*'],
                'AllowedMethods': ['GET', 'HEAD'],
                'AllowedOrigins': [
                    'http://localhost:5000',
                    'http://localhost:3000',
                    'http://127.0.0.1:5000',
                    'http://127.0.0.1:3000'
                ],
                'ExposeHeaders': [
                    'Content-Length',
                    'Content-Type',
                    'ETag',
                    'x-amz-request-id'
                ],
                'MaxAgeSeconds': 3000
            }
        ]
    }
    
    # Aplicar configuración CORS
    try:
        s3_client.put_bucket_cors(
            Bucket=bucket_name,
            CORSConfiguration=cors_configuration
        )
        
        print(f"\n✓ CORS configurado exitosamente en el bucket '{bucket_name}'")
        print("\nConfiguracion aplicada:")
        print("  - Métodos permitidos: GET, HEAD")
        print("  - Orígenes permitidos:")
        for origin in cors_configuration['CORSRules'][0]['AllowedOrigins']:
            print(f"    • {origin}")
        print(f"  - Max age: {cors_configuration['CORSRules'][0]['MaxAgeSeconds']} segundos")
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        error_msg = e.response['Error']['Message']
        
        print(f"\n✗ ERROR al configurar CORS: {error_code}")
        print(f"  Mensaje: {error_msg}")
        
        if error_code == 'AccessDenied':
            print("\nEl usuario AWS no tiene permisos para modificar CORS.")
            print("Permisos necesarios: s3:PutBucketCORS")
        elif error_code == 'NoSuchBucket':
            print(f"\nEl bucket '{bucket_name}' no existe.")
            print("Verifica el nombre del bucket en S3_BUCKET_RECORDINGS")
        
        sys.exit(1)
    
    except Exception as e:
        print(f"\n✗ ERROR inesperado: {e}")
        sys.exit(1)
    
    # Verificar configuración
    print("\nVerificando configuración CORS...")
    try:
        response = s3_client.get_bucket_cors(Bucket=bucket_name)
        print("✓ CORS verificado exitosamente")
        print(f"\nReglas CORS actuales: {len(response['CORSRules'])} regla(s)")
        
    except ClientError as e:
        if e.response['Error']['Code'] == 'NoSuchCORSConfiguration':
            print("✗ No se encontró configuración CORS (esto no debería pasar)")
        else:
            print(f"✗ Error al verificar CORS: {e}")
    
    print("\n" + "="*60)
    print("CORS configurado correctamente.")
    print("Ahora puedes usar el reproductor de audio en la aplicación.")
    print("="*60 + "\n")


if __name__ == "__main__":
    print("="*60)
    print("  Configurador de CORS para S3")
    print("  Meetings Summarizer")
    print("="*60)
    
    configure_cors()


