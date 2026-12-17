# Contrato de integración: API espectral v1

La API devuelve JSON UTF-8 y ofrece consultas HTTP `GET`. La URL base depende del despliegue. Actualmente no exige autenticación. La documentación interactiva y el esquema OpenAPI no se publican; ocultarlos no impide que se consulten las rutas conocidas.

## Colecciones

`GET /v1/collections` devuelve todas las colecciones ordenadas por nombre y, en caso de empate, por identificador:

```json
{"items": [{"id": 1, "name": "Kremer", "description": null, "spectrum_count": 244, "reflectance_count": 244, "illumination_count": 0}], "total": 1}
```

Los valores del ejemplo son ilustrativos. `id` identifica la colección en la base actual; puede cambiar si se reinicializa el catálogo. Las colecciones incluyen tanto reflectancias como iluminación.

## Paletas

`GET /v1/palettes` devuelve todas las paletas, ordenadas por nombre y por ID en caso de empate, en un objeto con `items` y `total`. `GET /v1/palettes/{palette_id}` devuelve una paleta por su ID. Cada objeto contiene:

```json
{
  "id": 1, "key": "ejemplo", "name": "Paleta de ejemplo", "type": "historical",
  "style": null, "region": null, "approximate_start_year": null,
  "approximate_end_year": null, "collection_id": null, "pigment_count": 2
}
```

Los datos son ilustrativos. `type` es `historical` o `commercial`. Los campos opcionales pueden ser `null`; los años son aproximados. `pigment_count` cuenta las entradas asociadas, incluidas las repetidas si una paleta contiene varias entradas para el mismo espectro. Una paleta sin entradas tiene un recuento de cero.

`GET /v1/palettes/{palette_id}/spectra` devuelve los pigmentos asociados a una paleta como espectros. Admite `limit`, `offset` e `include_values` con las mismas reglas que el listado de espectros de colección. La respuesta contiene `items`, `total`, `limit` y `offset`; `total` cuenta las entradas de la paleta. Cada elemento tiene los campos habituales de un espectro más `palette_entry_id`, identificador de la asociación, y `position`, su posición en la paleta. Los resultados se ordenan por `position` ascendente y después por `palette_entry_id`. Una paleta vacía devuelve `items: []` y `total: 0`. Con `include_values=true` se incluyen los valores espectrales y los demás campos de detalle.

## Listado de espectros de una colección

`GET /v1/collections/{collection_id}/spectra`

Parámetros opcionales:

| Parámetro | Tipo | Valor predeterminado | Descripción |
|---|---|---:|---|
| `limit` | entero | 100 | Elementos por página, entre 1 y 500. |
| `offset` | entero | 0 | Número de elementos que se omiten, no negativo. |
| `spectrum_type` | texto | sin filtro | `reflectance` o `illumination`. |
| `include_values` | booleano | `false` | Si es `true`, incluye vector, longitudes de onda explícitas, autores y metadatos de detalle. |

La respuesta contiene `items`, `total`, `limit` y `offset`. `total` cuenta todos los resultados que cumplen el filtro, no solo la página. El orden es por ID ascendente. Los nombres pueden repetirse, por lo que las aplicaciones deben identificar los registros por `id`.

```json
{
  "items": [{
    "id": 1, "name": "muestra", "spectrum_type": "reflectance", "collection_id": 1,
    "spectral_grid": {"start_nm": 380, "step_nm": 10, "sample_count": 36, "end_nm": 730},
    "illumination_category": null, "source": null, "value_unit": null,
    "attribution_status": null, "selection_status": null
  }],
  "total": 244, "limit": 100, "offset": 0
}
```

## Espectro completo

`GET /v1/spectra/{spectrum_id}` devuelve un objeto con los mismos campos del listado y los campos de detalle que también se obtienen mediante `include_values=true`:

- `spectral_values`: array numérico en el orden de longitud de onda.
- `spectral_grid`: `start_nm`, `step_nm`, `sample_count`, `end_nm` y `wavelengths_nm`. En una malla regular, `wavelengths_nm` es `null` y el valor `i` de índice cero corresponde a `start_nm + i * step_nm`. En una malla irregular, `start_nm` y `step_nm` son `null` y `wavelengths_nm[i]` corresponde a `spectral_values[i]`.
- `authors`: lista de objetos con `name`, `role` e `identity_status`; puede estar vacía si no se ha identificado la autoría.
- Datos colorimétricos disponibles: `classification_code`, `lab_l`, `lab_a`, `lab_b`, `xyz_x`, `xyz_y`, `xyz_z`, `rgb_r`, `rgb_g`, `rgb_b`, `hue`, `chroma` y `density`.
- Datos de iluminación disponibles: `quantity`, `normalization_method`, `normalization_details`, `source_version`, `source_collection`, `source_key`, `source_url`, `source_record` e `illumination_properties` (objeto de propiedades adicionales).

Los campos desconocidos o que no corresponden al tipo de espectro son `null`; `illumination_properties` puede ser `{}`. El proveedor en `source` no implica autoría. La unidad puede ser desconocida y los valores no se normalizan al servirlos.

## Iluminación

`GET /v1/illuminations` devuelve espectros de iluminación, incluidos iluminantes de referencia y fuentes medidas. Admite `limit`, `offset` e `include_values` con las mismas reglas y formato de respuesta del listado anterior. `illumination_category` distingue `reference_illuminant`, `reference_light_source` y `measured_source`; `selection_status` puede indicar que se trata de un candidato.

## Estado y errores

`GET /health/live` comprueba el proceso y `GET /health/ready` comprueba también el acceso al catálogo; ambos devuelven `{"status":"ok"}` cuando están disponibles.

- `404`: colección, paleta o espectro no encontrado.
- `422`: identificador o parámetros de consulta inválidos.
- `503`: configuración o conexión a la base de datos no disponible.
- `405`: método no permitido.

Los errores siguen el formato de FastAPI con un campo `detail`. La paginación por desplazamiento puede variar si cambian los datos durante la lectura de varias páginas. No se garantiza cobertura espectral común ni se interpola o extrapola ningún vector.
