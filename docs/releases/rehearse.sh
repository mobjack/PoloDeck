#!/bin/bash
set -euo pipefail
# Each invocation owns only resources carrying its unique evidence-directory token.
E=$(mktemp -d "${TMPDIR:-/tmp}/polodeck-release-rehearsal.XXXXXXXX")
OWNER=$(basename "$E")
LABEL="polodeck.rehearsal.owner=$OWNER"
DB="$OWNER-db"
NET="$OWNER-net"
echo "Evidence: $E"
cleanup() {
  local id
  # Labels also cover resources created before a failing Docker command returns.
  for id in $(docker ps -aq --filter "label=$LABEL" 2>/dev/null); do
    if [[ $(docker inspect --format '{{index .Config.Labels "polodeck.rehearsal.owner"}}' "$id" 2>/dev/null) == "$OWNER" ]]; then
      docker rm -f "$id" >/dev/null 2>&1 || true
    fi
  done
  for id in $(docker network ls -q --filter "label=$LABEL" 2>/dev/null); do
    if [[ $(docker network inspect --format '{{index .Labels "polodeck.rehearsal.owner"}}' "$id" 2>/dev/null) == "$OWNER" ]]; then
      docker network rm "$id" >/dev/null 2>&1 || true
    fi
  done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
docker network create --label "$LABEL" "$NET"
docker run --label "$LABEL" -d --name "$DB" --network "$NET" -e POSTGRES_PASSWORD=review postgres:16-alpine
for n in $(seq 1 30); do docker exec "$DB" pg_isready -U postgres && break; sleep 1; done
for db in upgrade restored rollback; do docker exec "$DB" createdb -U postgres "$db"; done
# Prior production migration history, executed by prior Prisma client.
docker run --label "$LABEL" --rm --network "$NET" -e DATABASE_URL="postgresql://postgres:review@$DB:5432/upgrade" polodeck-review-prior-api npx prisma migrate deploy
cat <<'SQL' | docker exec -i "$DB" psql -v ON_ERROR_STOP=1 -U postgres upgrade
INSERT INTO "GameDay" (id,date,location,"defaultQuarterDurationMs","defaultBreakBetweenQuartersMs","defaultHalftimeDurationMs","updatedAt") VALUES ('day','2026-12-01','Recovery fixture',480000,120000,300000,now());
INSERT INTO "Game" (id,"gameDayId","homeTeamName","awayTeamName","totalPeriods","updatedAt") VALUES ('game','day','Home','Away',4,now());
INSERT INTO "Score" VALUES ('score','game',2,1);
INSERT INTO "Player" (id,"gameId","teamSide","capNumber","playerName","updatedAt") VALUES ('player','game','HOME','1A','Recovery Player',now());
INSERT INTO "GameEvent" (id,"gameId","eventType",payload,source) VALUES ('goal','game','GOAL_HOME','{"capNumber":"1A"}','fixture');
INSERT INTO "Device" (id,"clientId",type,name,"gameId","lastCheckInAt","updatedAt") VALUES ('device','fixture-client','SCOREBOARD','Fixture','game',now(),now());
SQL
fingerprint(){ docker exec "$DB" psql -At -U postgres "$1" -c 'SELECT md5(string_agg(row_to_json(t)::text, '\''|'\'' ORDER BY id)) FROM (SELECT id,"gameId","eventType",payload,source FROM "GameEvent") t; SELECT "homeScore","awayScore" FROM "Score"; SELECT id,"capNumber","playerName" FROM "Player"; SELECT id,"clientId","gameId" FROM "Device"; SELECT id,location FROM "GameDay";'; }
fingerprint upgrade > "$E/before.txt"
docker exec "$DB" pg_dump -U postgres upgrade > "$E/prior-backup.sql"
chmod 600 "$E/prior-backup.sql"
docker exec -i "$DB" psql -v ON_ERROR_STOP=1 -U postgres restored < "$E/prior-backup.sql"
fingerprint restored > "$E/restored.txt"
diff "$E/before.txt" "$E/restored.txt"
docker run --label "$LABEL" --rm --network "$NET" -e DATABASE_URL="postgresql://postgres:review@$DB:5432/upgrade" polodeck-review-api:arm64 npx prisma migrate deploy
fingerprint upgrade > "$E/after-upgrade.txt"
diff "$E/before.txt" "$E/after-upgrade.txt"
docker exec "$DB" psql -U postgres upgrade -c 'SELECT "timeoutPreset","fullTimeoutsRegulation","shortTimeouts","shotClockTwentyReset" FROM "GameDay";' > "$E/migration-defaults.txt"
docker exec "$DB" psql -U postgres upgrade -c 'INSERT INTO "GameEvent" (id,"gameId","eventType",payload,source) VALUES ('\''card'\'','\''game'\'','\''CARD_ISSUED'\'','\''{"teamSide":"HOME","capNumber":"1A","color":"YELLOW"}'\'','\''fixture'\'');'
set +e
docker run --label "$LABEL" --rm --network "$NET" -e DATABASE_URL="postgresql://postgres:review@$DB:5432/upgrade" polodeck-review-prior-api node -e 'const {PrismaClient}=require("./dist/generated/prisma");const p=new PrismaClient();p.gameEvent.findMany().then(console.log).catch(e=>{console.error(e.message);process.exitCode=1}).finally(()=>p.$disconnect())' > "$E/old-client-card.txt" 2>&1
code=$?
set -e
echo "old client with CARD_ISSUED exit=$code"
test "$code" -ne 0
docker exec -i "$DB" psql -v ON_ERROR_STOP=1 -U postgres rollback < "$E/prior-backup.sql"
fingerprint rollback > "$E/rollback.txt"
diff "$E/before.txt" "$E/rollback.txt"
docker run --label "$LABEL" --rm --network "$NET" -e DATABASE_URL="postgresql://postgres:review@$DB:5432/rollback" polodeck-review-prior-api node -e 'const {PrismaClient}=require("./dist/generated/prisma");const p=new PrismaClient();p.gameEvent.findMany().then(x=>{if(x.length!==1)throw Error("count");console.log("prior client restored data OK")}).finally(()=>p.$disconnect())'
echo 'UPGRADE BACKUP RESTORE ROLLBACK PASS'
