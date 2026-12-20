import logging
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from src.config import settings
from src.db.session import init_db
from src.engines.orchestrator import TwoBrainOrchestrator
from src.engines.scanner import scan_matches

logging.basicConfig(level=logging.INFO)
orchestrator = TwoBrainOrchestrator()


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "PROJECT LEGENDARY AI v2.0 online.\n"
        "Paste football matches (one per line), e.g.:\n"
        "Manchester City vs Arsenal\n"
        "Liverpool vs Chelsea"
    )


async def handle_matches(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text or ""
    matches = scan_matches(text)
    if not matches:
        await update.message.reply_text("No matches detected. Use 'Team A vs Team B'.")
        return

    await update.message.reply_text(f"Analyzing {len(matches)} match(es)...")

    for m in matches:
        research, math_rep, from_cache = await orchestrator.evaluate_match(m, bankroll=settings.default_bankroll)
        tag = "CACHED" if from_cache else "LIVE"
        traps = ", ".join(math_rep.trap_flags) if math_rep.trap_flags else "None"

        if math_rep.confidence_tier == "NO_DATA":
            msg = (
                f"*{m.home_team} vs {m.away_team}* [{tag}]\n"
                f"Decision: `NO_DATA`\n"
                f"Note: {research.summary}\n"
                f"Flags: {traps}"
            )
        else:
            probs = (
                f"1: {math_rep.home_win:.0%} | X: {math_rep.draw:.0%} | 2: {math_rep.away_win:.0%}\n"
                f"O2.5: {math_rep.over_25:.0%} | U2.5: {math_rep.under_25:.0%} | BTTS: {math_rep.btts_yes:.0%}"
            )
            value_lines = [
                f"- {e.market}: odds {e.decimal_odds:.2f}, EV {e.ev:+.1%}"
                for e in math_rep.edges if e.is_value and e.decimal_odds and e.ev is not None
            ]
            edges_txt = "\n".join(value_lines) if value_lines else "No positive EV edge found."
            msg = (
                f"*{m.home_team} vs {m.away_team}* [{tag}]\n"
                f"Decision: `{math_rep.confidence_tier}` | Paper Stake: `${math_rep.recommended_stake:.2f}`\n"
                f"{probs}\n\n"
                f"*Value Edges:*\n{edges_txt}\n\n"
                f"*Traps:* {traps}\n"
                f"*Summary:* {research.summary}"
            )
        await update.message.reply_text(msg, parse_mode="Markdown")


async def post_init(app: Application) -> None:
    await init_db()


def main() -> None:
    app = Application.builder().token(settings.telegram_bot_token).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_matches))
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
