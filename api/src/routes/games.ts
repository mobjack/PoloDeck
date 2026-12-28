import type { FastifyInstance } from "fastify";
import { DeviceType, TeamSide } from "../lib/prisma";
import { env } from "../config/env";
import {
  addPlayerBodySchema,
  createExclusionBodySchema,
  createGameBodySchema,
  createGameDayBodySchema,
  deviceCheckInBodySchema,
  displayClientIdParamSchema,
  displaySyncBodySchema,
  deviceIdParamSchema,
  exclusionIdParamSchema,
  gameDayIdParamSchema,
  gameIdParamSchema,
  patchDeviceBodySchema,
  setActiveGameBodySchema,
  resetShotClockBodySchema,
  setClockBodySchema,
  setGamePeriodBodySchema,
  triggerHornBodySchema,
  updateGameBodySchema,
  updateGameDayBodySchema,
  replaceRosterBodySchema,
  scoreCommandBodySchema,
  eventLogRebuildBodySchema,
} from "../schemas/game.schemas";
import { GameService } from "../services/game.service";
import { buildDisplaySyncResponse } from "../services/displaySync";

export async function registerGameRoutes(app: FastifyInstance) {
  const service = new GameService(app);

  // Game days
  app.post("/game-days", async (request, reply) => {
    const body = createGameDayBodySchema.parse(request.body);
    const gameDay = await service.createGameDay(body);
    reply.code(201);
    return gameDay;
  });

  app.get("/game-days", async () => {
    return service.listGameDays();
  });

  app.get("/game-days/:gameDayId", async (request) => {
    const params = gameDayIdParamSchema.parse(request.params);
    return service.getGameDay(params.gameDayId);
  });

  app.patch("/game-days/:gameDayId", async (request) => {
    const params = gameDayIdParamSchema.parse(request.params);
    const body = updateGameDayBodySchema.parse(request.body);
    return service.updateGameDay(params.gameDayId, body);
  });

  app.put("/game-days/:gameDayId/active-game", async (request) => {
    const params = gameDayIdParamSchema.parse(request.params);
    const body = setActiveGameBodySchema.parse(request.body);
    return service.setActiveGame(params.gameDayId, body.gameId);
  });

  app.delete("/game-days/:gameDayId", async (request, reply) => {
    const params = gameDayIdParamSchema.parse(request.params);
    await service.deleteGameDay(params.gameDayId);
    reply.code(204);
  });

  app.post("/games", async (request, reply) => {
    const body = createGameBodySchema.parse(request.body);
    const aggregate = await service.createGame(body);
    reply.code(201);
    return aggregate;
  });

  app.patch("/games/:id", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    const body = updateGameBodySchema.parse(request.body);
    return service.updateGame(params.id, body);
  });

  app.delete("/games/:id", async (request, reply) => {
    const params = gameIdParamSchema.parse(request.params);
    await service.deleteGame(params.id);
    reply.code(204);
  });

  app.get("/games", async () => {
    return service.listGames();
  });

  app.get("/games/:id", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    return service.getGameAggregate(params.id);
  });

  // Global devices & capabilities (one server -> one game, many devices)
  app.post("/devices/check-in", async (request) => {
    const body = deviceCheckInBodySchema.parse(request.body);
    const device = await service.checkInDevice({
      clientId: body.clientId,
      name: body.name,
      role: body.role,
    });

    return {
      device,
      config: {
        heartbeatIntervalMs: env.DEVICE_HEARTBEAT_INTERVAL_MS,
        staleAfterMs: env.DEVICE_STALE_AFTER_MS,
      },
    };
  });

  app.patch("/devices/:deviceId", async (request) => {
    const params = deviceIdParamSchema.parse(request.params);
    const body = patchDeviceBodySchema.parse(request.body);
    const type = body.type !== undefined ? (body.type as DeviceType) : undefined;
    return service.patchDevice(params.deviceId, { type });
  });

  app.delete("/devices/:deviceId", async (request, reply) => {
    const params = deviceIdParamSchema.parse(request.params);
    await service.deleteDevice(params.deviceId);
    reply.code(204);
  });

  app.get("/devices", async () => {
    return service.listAllDevices();
  });

  app.get("/capabilities", async () => {
    return service.getGlobalDeviceCapabilities();
  });

  // ESP32-S3 display protocol. Check-in and state synchronization intentionally
  // use ordinary HTTP so firmware bring-up does not depend on a Socket.IO client.
  app.post("/displays/:clientId/sync", async (request) => {
    const params = displayClientIdParamSchema.parse(request.params);
    const body = displaySyncBodySchema.parse(request.body ?? {});
    const device = await service.checkInDevice({
      clientId: params.clientId,
      name: body.name ?? (body.firmwareVersion ? `ESP32-S3 ${body.firmwareVersion}` : undefined),
    });
    const game = device.gameId ? await service.getGameAggregate(device.gameId) : null;
    return buildDisplaySyncResponse({ device, game });
  });

  // Server-authoritative active game (timer controller follows this).
  app.get("/active-game", async () => {
    return service.getActiveGameSummary();
  });

  // Score commands
  app.post("/games/:id/score/home/increment", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    return service.adjustScore(params.id, TeamSide.HOME, 1);
  });

  app.post("/games/:id/score/home/decrement", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    return service.adjustScore(params.id, TeamSide.HOME, -1 as const);
  });

  app.post("/games/:id/score/away/increment", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    return service.adjustScore(params.id, TeamSide.AWAY, 1);
  });

  app.post("/games/:id/score/away/decrement", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    return service.adjustScore(params.id, TeamSide.AWAY, -1 as const);
  });

  app.post("/games/:id/score-command", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    const body = scoreCommandBodySchema.parse(request.body);
    return service.applyScoreCommand(params.id, body);
  });

  app.post("/games/:id/event-log/rebuild", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    const body = eventLogRebuildBodySchema.parse(request.body);
    return service.rebuildGameFromEventLog(params.id, body.events);
  });

  // Game clock
  app.post("/games/:id/game-clock/start", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    return service.startGameClock(params.id);
  });

  app.post("/games/:id/game-clock/stop", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    return service.stopGameClock(params.id);
  });

  app.post("/games/:id/game-clock/set", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    const body = setClockBodySchema.parse(request.body);
    return service.setGameClock(params.id, body.remainingMs);
  });

  // Shot clock
  app.post("/games/:id/shot-clock/start", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    return service.startShotClock(params.id);
  });

  app.post("/games/:id/shot-clock/stop", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    return service.stopShotClock(params.id);
  });

  app.post("/games/:id/shot-clock/reset", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    const body = resetShotClockBodySchema.parse(request.body ?? {});
    return service.resetShotClock(params.id, body.remainingMs);
  });

  app.post("/games/:id/shot-clock/undo-reset", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    return service.undoLastShotClockReset(params.id);
  });

  app.post("/games/:id/shot-clock/set", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    const body = setClockBodySchema.parse(request.body);
    return service.setShotClock(params.id, body.remainingMs);
  });

  // Period
  app.post("/games/:id/period/advance", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    return service.advancePeriod(params.id);
  });

  app.post("/games/:id/period/set", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    const body = setGamePeriodBodySchema.parse(request.body);
    return service.setGamePeriod(params.id, body.period, {
      halftime: body.halftime,
    });
  });

  // Roster
  app.post("/games/:id/roster/home/player", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    const body = addPlayerBodySchema.parse(request.body);
    return service.addPlayer(params.id, TeamSide.HOME, body);
  });

  app.post("/games/:id/roster/away/player", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    const body = addPlayerBodySchema.parse(request.body);
    return service.addPlayer(params.id, TeamSide.AWAY, body);
  });

  app.get("/games/:id/roster", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    const game = await service.getGameAggregate(params.id);
    return game.players;
  });

  app.post("/games/:id/roster/replace", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    const body = replaceRosterBodySchema.parse(request.body);
    return service.replaceRoster(params.id, body);
  });

  // Exclusions
  app.post("/games/:id/exclusions", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    const body = createExclusionBodySchema.parse(request.body);
    return service.createExclusion(params.id, body);
  });

  app.get("/games/:id/exclusions/active", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    return service.getActiveExclusions(params.id);
  });

  app.post("/games/:id/exclusions/:exclusionId/clear", async (request) => {
    const params = exclusionIdParamSchema.parse(request.params);
    return service.clearExclusion(params.id, params.exclusionId);
  });

  // Timeouts
  app.post("/games/:id/timeouts/home/full", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    return service.useTimeout(params.id, TeamSide.HOME, "full");
  });

  app.post("/games/:id/timeouts/home/short", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    return service.useTimeout(params.id, TeamSide.HOME, "short");
  });

  app.post("/games/:id/timeouts/away/full", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    return service.useTimeout(params.id, TeamSide.AWAY, "full");
  });

  app.post("/games/:id/timeouts/away/short", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    return service.useTimeout(params.id, TeamSide.AWAY, "short");
  });

  app.get("/games/:id/timeouts", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    const game = await service.getGameAggregate(params.id);
    return game.timeoutStates;
  });

  // Horn
  app.post("/games/:id/horn/trigger", async (request) => {
    const params = gameIdParamSchema.parse(request.params);
    const body = triggerHornBodySchema.parse(request.body ?? {});
    return service.triggerHorn(params.id, body.reason);
  });
}
