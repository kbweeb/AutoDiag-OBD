#!/bin/sh
# Render gives the database as separate parts; Spring needs a JDBC URL.
if [ -n "$DB_HOST" ]; then
  export SPRING_DATASOURCE_URL="jdbc:postgresql://${DB_HOST}:${DB_PORT:-5432}/${DB_NAME}"
  export SPRING_DATASOURCE_USERNAME="$DB_USER"
  export SPRING_DATASOURCE_PASSWORD="$DB_PASSWORD"
fi
exec java $JAVA_OPTS -Dserver.port="${PORT:-8081}" -jar /app/app.jar
