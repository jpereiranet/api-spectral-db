# API del catálogo espectral

Servicio HTTP de solo lectura para consultar el catálogo PostgreSQL. Las rutas están abiertas y no requieren autenticación. La API no ejecuta migraciones ni permite consultas SQL arbitrarias.

## Configuración

| Variable | Uso |
|---|---|
| `DATABASE_URL` | Obligatoria. URL PostgreSQL del usuario de lectura, por ejemplo `postgresql://spectral_reader:contraseña@postgres:5432/spectral_db`. |
| `CORS_ORIGINS` | Opcional. Orígenes web separados por comas, por ejemplo `https://mi-aplicacion.example`. Sin configurar, el navegador no permite acceso desde otros orígenes; los clientes de servidor no necesitan CORS. Se puede usar `*` para permitir todos los orígenes. |

La URL se pasa al contenedor en tiempo de ejecución. No debe guardarse con credenciales en el repositorio ni en la imagen. Si Coolify y PostgreSQL se ejecutan en máquinas o redes distintas, el host de la URL debe ser accesible desde el contenedor. Los caracteres especiales de la contraseña deben codificarse para su uso en una URL.

Se recomienda un usuario PostgreSQL específico con permisos `CONNECT` a la base, `USAGE` en `spectral` y `SELECT` sobre sus tablas. La cuenta no debe tener permisos de escritura ni ser propietaria de las tablas. Por ejemplo, ejecutado por un administrador con el usuario de lectura ya creado:

```sql
GRANT CONNECT ON DATABASE spectral_db TO spectral_reader;
GRANT USAGE ON SCHEMA spectral TO spectral_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA spectral TO spectral_reader;
```

Los permisos sobre tablas nuevas deben gestionarse también al crear futuras migraciones. Cada transacción de la API se abre además en modo `READ ONLY`.

## Rutas

- `GET /v1/collections`: todas las colecciones, con recuentos por tipo.
- `GET /v1/collections/{id}/spectra`: elementos de la colección. Admite `limit` (1–500; por defecto 100), `offset` (por defecto 0), `spectrum_type=reflectance|illumination` e `include_values=true` para incluir vectores, autoría y detalles.
- `GET /v1/spectra/{id}`: espectro completo, malla, autoría y metadatos disponibles.
- `GET /v1/illuminations`: fuentes e iluminantes de referencia, con la misma paginación y opción `include_values`.
- `GET /health/live`: comprueba que el proceso responde. `GET /health/ready` comprueba además el acceso al catálogo en PostgreSQL.
- El contrato de integración está documentado localmente en [API_CONTRATO.md](API_CONTRATO.md). Las rutas de documentación interactiva y OpenAPI están deshabilitadas.

Las listas paginadas devuelven `items`, `total`, `limit` y `offset`, ordenadas por identificador. Los identificadores son los de la base actual. Un recurso inexistente devuelve 404, los parámetros inválidos 422 y la indisponibilidad de la base 503.

La malla regular incluye `start_nm`, `step_nm`, `end_nm` y `sample_count`, con `wavelengths_nm: null` en el detalle. Para una malla irregular, `start_nm` y `step_nm` son nulos y `wavelengths_nm` contiene todas las posiciones. Los valores conservan su orden. Un dato desconocido se devuelve como `null`; el proveedor de los datos de iluminación no se presenta como autor. Los iluminantes cargados son candidatos y su selección se comunica en `selection_status`.

## Ejecución local

Desde este directorio, con Python 3.10+:

```bash
pip install -r requirements.txt
export DATABASE_URL='postgresql://spectral_reader:contraseña@host:5432/spectral_db'
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

En PowerShell, usar `$env:DATABASE_URL = '...'`. La aplicación lee las variables del entorno, no carga automáticamente archivos `.env`. Para las pruebas de integración, instalar además `pytest` y `httpx`, configurar `DATABASE_URL` y ejecutar `python -m pytest` desde este directorio. Las pruebas leen el catálogo existente sin escribir en él.

## Docker y Coolify

Para desplegar con Compose en Coolify, seleccionar **Docker Compose** como método de construcción, establecer el directorio base en `/spectral_api` si la raíz del repositorio es `spectral_db`, y la ubicación del archivo Compose en `/docker-compose.yaml` relativa a esa base. Configurar `DATABASE_URL` y, si hace falta, `CORS_ORIGINS` en las variables de entorno de Coolify. Asignar al servicio `api` un dominio que dirija al puerto interno **8000**. El archivo incluye una comprobación de salud que consulta `/health/ready`. El puerto no se publica directamente en el servidor: el acceso se configura mediante el dominio y el proxy de Coolify.

Para probar Compose en el equipo local, copiar `.env.example` a `.env`, configurar la conexión y ejecutar:

```bash
docker compose -f docker-compose.yaml -f docker-compose.local.yaml up --build
```

El archivo adicional publica el puerto únicamente en `127.0.0.1:8000`. PostgreSQL debe ser accesible desde el contenedor; `localhost` en `DATABASE_URL` se refiere al propio contenedor. Para parar los servicios, ejecutar `docker compose -f docker-compose.yaml -f docker-compose.local.yaml down`.

También se puede desplegar sin Compose:

El directorio de construcción es `spectral_api` y el Dockerfile está en su raíz. En Coolify, seleccionar el método de construcción Dockerfile, configurar la ruta base como `/spectral_api` si el repositorio raíz es `spectral_db`, y la ubicación del Dockerfile como `/Dockerfile` relativa a esa base. Configurar `DATABASE_URL` como variable de ejecución y `8000` en **Ports Exposes**. El proceso escucha en `0.0.0.0:8000`. Configurar el dominio y, si se desea, una comprobación HTTP en `/health/ready` por el puerto 8000.

Si se construye localmente desde este directorio:

```bash
docker build -t spectral-api .
docker run --rm -p 8000:8000 --env-file .env spectral-api
```

La API es pública y permite leer los datos publicados mientras no se añada autenticación. El usuario de PostgreSQL de solo lectura limita las capacidades de la conexión, pero no restringe quién puede consultar la API.
