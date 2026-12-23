FROM postgres:16-alpine
RUN apk add --no-cache openssl
COPY backup.sh restore.sh /scripts/
ENTRYPOINT ["sh", "/scripts/backup.sh"]
