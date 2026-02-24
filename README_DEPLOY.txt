# INSTRUCCIONES DE DESPLIEGUE (Linux / Server)

Archivos entregados:
1. bpo_oracle_image.tar      (La imagen Docker completa)
2. .env                      (Variables de entorno y credenciales)
3. docker-compose.prod.yml   (Definición del servicio para PROD)
4. run_full_cycle_prod.sh    (Script de ejecución)

## PASO 1: Cargar la Imagen
Ejecutar en el servidor:
   docker load -i bpo_oracle_image.tar

## PASO 2: Configuración
1. Colocar el archivo `.env` en la misma carpeta.
2. Editar `docker-compose.prod.yml`:
   - Verificar la sección `volumes`.
   - Mapear la carpeta local del servidor donde se guardarán los archivos hacia `/lakehouse/default`.
   - Ejemplo: 
     - ./datos_adjuntos:/lakehouse/default

## PASO 3: Ejecución
Dar permisos de ejecución al script si es necesario:
   chmod +x run_full_cycle_prod.sh

Ejecutar el proceso:
   ./run_full_cycle_prod.sh

NOTA: Este script usa `docker-compose.prod.yml` que levanta la imagen cargada (NO intenta construirla).
