import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, isDatabaseUnavailableError } from "../api/client";
import type { GameDay, GameOnDay, UpdateGameDayInput } from "../types/gameDay";
import { TimeoutRulesFields } from "../components/TimeoutRulesFields";
import { HIGH_SCHOOL_TIMEOUT_RULES } from "../lib/timeoutRules";
import {
  ApiErrorDisplay,
  DatabaseUnavailable,
  formatApiErrorMessage,
} from "../components/DatabaseUnavailable";

const DELETE_PHRASE = "delete now";

type DeleteTarget =
  | { kind: "day" }
  | { kind: "game"; gameId: string; label: string };

export function EditGameDay() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [gameDay, setGameDay] = useState<GameDay | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [form, setForm] = useState<UpdateGameDayInput>({});
  const [deleteTarget, setDeleteTarget] = useState<DeleteTarget | null>(null);
  const [deleteConfirmText, setDeleteConfirmText] = useState("");
  const [deleteError, setDeleteError] = useState<unknown>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (!id) return;
    api.gameDays
      .get(id)
      .then((gd) => {
        setGameDay(gd);
        setForm({
          date: gd.date,
          location: gd.location,
          timeoutPreset: gd.timeoutPreset ?? HIGH_SCHOOL_TIMEOUT_RULES.timeoutPreset,
          fullTimeoutsRegulation:
            gd.fullTimeoutsRegulation ?? HIGH_SCHOOL_TIMEOUT_RULES.fullTimeoutsRegulation,
          shortTimeouts: gd.shortTimeouts ?? HIGH_SCHOOL_TIMEOUT_RULES.shortTimeouts,
          fullTimeoutsOvertime:
            gd.fullTimeoutsOvertime ?? HIGH_SCHOOL_TIMEOUT_RULES.fullTimeoutsOvertime,
          separateOvertimeTimeouts:
            gd.separateOvertimeTimeouts ?? HIGH_SCHOOL_TIMEOUT_RULES.separateOvertimeTimeouts,
          fullTimeoutDurationSec:
            gd.fullTimeoutDurationSec ?? HIGH_SCHOOL_TIMEOUT_RULES.fullTimeoutDurationSec,
          shortTimeoutDurationSec:
            gd.shortTimeoutDurationSec ?? HIGH_SCHOOL_TIMEOUT_RULES.shortTimeoutDurationSec,
          shotClockTwentyReset: gd.shotClockTwentyReset ?? false,
        });
      })
      .catch((e) => setError(e))
      .finally(() => setLoading(false));
  }, [id]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!id) return;
    setError(null);
    api.gameDays
      .update(id, form)
      .then(() => navigate(`/game-days/${id}`))
      .catch((e) => setError(e));
  };

  const openDelete = (target: DeleteTarget) => {
    setDeleteTarget(target);
    setDeleteConfirmText("");
    setDeleteError(null);
  };

  const closeDelete = () => {
    if (deleting) return;
    setDeleteTarget(null);
    setDeleteConfirmText("");
    setDeleteError(null);
  };

  const deleteConfirmed = deleteConfirmText.trim() === DELETE_PHRASE;

  const handleDelete = async () => {
    if (!id || !deleteTarget || !deleteConfirmed || deleting) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      if (deleteTarget.kind === "day") {
        await api.gameDays.delete(id);
        navigate("/");
        return;
      }
      await api.games.delete(deleteTarget.gameId);
      const next = await api.gameDays.get(id);
      setGameDay(next);
      setDeleteTarget(null);
      setDeleteConfirmText("");
    } catch (e) {
      setDeleteError(e);
    } finally {
      setDeleting(false);
    }
  };

  if (loading) return <p>Loading…</p>;
  if (error && !gameDay) return <ApiErrorDisplay error={error} />;
  if (!gameDay) return <p>Game day not found.</p>;

  if (isDatabaseUnavailableError(error)) {
    return <DatabaseUnavailable />;
  }

  return (
    <div className="page page--left page--game-day-edit">
      <header className="page-header page-header--stacked">
        <Link to={`/game-days/${id}`}>← Back to game day</Link>
        <h1>Edit game day</h1>
      </header>

      <form onSubmit={handleSubmit} className="form form--landscape">
        {error != null ? (
          <p className="error">{formatApiErrorMessage(error)}</p>
        ) : null}
        <div className="game-day-edit-identity">
          <label>
            Date
            <input
              type="date"
              value={form.date ?? ""}
              onChange={(e) => setForm((f) => ({ ...f, date: e.target.value }))}
              required
            />
          </label>
          <label>
            Location
            <input
              type="text"
              value={form.location ?? ""}
              onChange={(e) => setForm((f) => ({ ...f, location: e.target.value }))}
              required
            />
          </label>
        </div>
        <TimeoutRulesFields
          value={{
            timeoutPreset: form.timeoutPreset ?? HIGH_SCHOOL_TIMEOUT_RULES.timeoutPreset,
            fullTimeoutsRegulation:
              form.fullTimeoutsRegulation ?? HIGH_SCHOOL_TIMEOUT_RULES.fullTimeoutsRegulation,
            shortTimeouts: form.shortTimeouts ?? HIGH_SCHOOL_TIMEOUT_RULES.shortTimeouts,
            fullTimeoutsOvertime:
              form.fullTimeoutsOvertime ?? HIGH_SCHOOL_TIMEOUT_RULES.fullTimeoutsOvertime,
            separateOvertimeTimeouts:
              form.separateOvertimeTimeouts ?? HIGH_SCHOOL_TIMEOUT_RULES.separateOvertimeTimeouts,
            fullTimeoutDurationSec:
              form.fullTimeoutDurationSec ?? HIGH_SCHOOL_TIMEOUT_RULES.fullTimeoutDurationSec,
            shortTimeoutDurationSec:
              form.shortTimeoutDurationSec ?? HIGH_SCHOOL_TIMEOUT_RULES.shortTimeoutDurationSec,
          }}
          onChange={(rules) => setForm((current) => ({ ...current, ...rules }))}
          shotClockTwentyReset={form.shotClockTwentyReset ?? false}
          onShotClockTwentyResetChange={(shotClockTwentyReset) =>
            setForm((current) => ({ ...current, shotClockTwentyReset }))
          }
        />
        <div className="form-actions">
          <button type="submit" className="btn primary">
            Save
          </button>
          <Link to={`/game-days/${id}`} className="btn secondary">
            Cancel
          </Link>
        </div>
      </form>

      <section className="game-day-edit-games" aria-labelledby="edit-day-games-heading">
        <h2 id="edit-day-games-heading">Games</h2>
        <p className="game-day-edit-danger-text">
          Delete one game and leave the rest of the day in place.
        </p>
        {gameDay.games.length === 0 ? (
          <p className="game-day-edit-empty">No games on this day.</p>
        ) : (
          <ul className="game-day-edit-game-list">
            {gameDay.games.map((game) => (
              <GameDeleteRow
                key={game.id}
                game={game}
                isLive={gameDay.activeGameId === game.id}
                onDelete={() =>
                  openDelete({
                    kind: "game",
                    gameId: game.id,
                    label: `${game.homeTeamName} vs ${game.awayTeamName}`,
                  })
                }
              />
            ))}
          </ul>
        )}
      </section>

      <section className="game-day-edit-danger" aria-labelledby="edit-day-delete-heading">
        <h2 id="edit-day-delete-heading" className="game-day-edit-danger-title">
          Delete game day
        </h2>
        <p className="game-day-edit-danger-text">
          Permanently removes this day and every game on it, including scores, rosters, and
          clock history. This cannot be undone.
        </p>
        <button type="button" className="btn danger" onClick={() => openDelete({ kind: "day" })}>
          Delete game day…
        </button>
      </section>

      {deleteTarget ? (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal
          aria-labelledby="edit-day-delete-modal-title"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) closeDelete();
          }}
          onKeyDown={(e) => {
            if (e.key === "Escape") closeDelete();
          }}
        >
          <form
            className="modal"
            onMouseDown={(e) => e.stopPropagation()}
            onSubmit={(e) => {
              e.preventDefault();
              void handleDelete();
            }}
          >
            <h3 id="edit-day-delete-modal-title">
              {deleteTarget.kind === "day" ? "Delete this game day?" : "Delete this game?"}
            </h3>
            <p className="modal-text">
              {deleteTarget.kind === "day" ? (
                <>
                  You are about to permanently delete{" "}
                  <strong>
                    {gameDay.date} @ {gameDay.location}
                  </strong>
                  {gameDay.games.length === 0
                    ? "."
                    : gameDay.games.length === 1
                      ? " and its game."
                      : ` and all ${gameDay.games.length} games.`}
                </>
              ) : (
                <>
                  You are about to permanently delete <strong>{deleteTarget.label}</strong>. The
                  rest of this game day stays.
                </>
              )}
            </p>
            <p className="modal-warning">
              {deleteTarget.kind === "day"
                ? "Scores, rosters, and clock history for every game on this day will be removed."
                : "Score, roster, and clock history for this game will be removed."}
            </p>
            {deleteError != null ? (
              <p className="error">{formatApiErrorMessage(deleteError)}</p>
            ) : null}
            <label className="edit-game-delete-confirm-label">
              Type <strong>{DELETE_PHRASE}</strong> to confirm
              <input
                type="text"
                autoFocus
                autoComplete="off"
                spellCheck={false}
                value={deleteConfirmText}
                onChange={(e) => setDeleteConfirmText(e.target.value)}
                disabled={deleting}
              />
            </label>
            <div className="form-actions modal-actions">
              <button type="submit" className="btn danger" disabled={!deleteConfirmed || deleting}>
                {deleting
                  ? "Deleting…"
                  : deleteTarget.kind === "day"
                    ? "Delete game day"
                    : "Delete game"}
              </button>
              <button type="button" className="btn secondary" disabled={deleting} onClick={closeDelete}>
                Cancel
              </button>
            </div>
          </form>
        </div>
      ) : null}
    </div>
  );
}

function GameDeleteRow({
  game,
  isLive,
  onDelete,
}: {
  game: GameOnDay;
  isLive: boolean;
  onDelete: () => void;
}) {
  const score =
    game.score != null ? `${game.score.homeScore}–${game.score.awayScore}` : "—";
  return (
    <li className="game-day-edit-game-row">
      <div className="game-day-edit-game-matchup">
        <span>
          {game.homeTeamName} vs {game.awayTeamName}
        </span>
        <span className="game-day-edit-game-score">{score}</span>
        {isLive ? <span className="game-day-edit-game-live">Live</span> : null}
      </div>
      <button type="button" className="btn danger btn-compact" onClick={onDelete}>
        Delete game…
      </button>
    </li>
  );
}
