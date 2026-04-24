# Diccionario de Equivalencias · DFV

## Instalación

```bash
pip install flask requests openpyxl
```

## Uso

```bash
cd diccionario_app
python app.py
```

Abrí el navegador en: **http://localhost:5000**

## Cómo usar

1. **Seleccioná un laboratorio** en la barra lateral
2. **Mapeá los productos** manualmente usando el dropdown, o
3. **Usá el botón 🤖 Match IA** para que Claude sugiera los matches automáticamente
   - Primero ingresá tu API Key de Anthropic en la barra lateral (campo "API Key")
   - La key se guarda en el navegador, no en el servidor
4. **Revisá y confirmá** las sugerencias — los sugeridos aparecen en amarillo
5. **Exportá el CSV** cuando termines — ese archivo es el diccionario listo para usar en el sistema

## Archivos importantes

- `app.py` — Servidor Flask
- `data/diccionario.db` — Base de datos SQLite con todos los mapeos (se crea automáticamente)
- `labs_data.json` — Datos de labs y catálogo (generado desde los Excel)

## Agregar labs o productos nuevos

- **Nuevo lab**: Botón "Agregar laboratorio" en la barra lateral
- **Nuevo producto**: Con un lab seleccionado, botón "+ Producto" arriba a la derecha
- Los productos nuevos se agregan en memoria (se pierden al reiniciar)
  - Para que persistan, agregalos al Excel `lista_productos_lab.xlsx` y regenerá `labs_data.json`
