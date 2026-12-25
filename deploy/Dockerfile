FROM postgres:16-alpine
# Security updates that are newer than the base image. gosu is only for the database server itself.
RUN apk upgrade --no-cache && apk add --no-cache openssl && rm -f /usr/local/bin/gosu
COPY backup.sh restore.sh /scripts/
ENTRYPOINT ["sh", "/scripts/backup.sh"]
