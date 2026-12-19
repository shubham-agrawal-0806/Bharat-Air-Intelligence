"""
dashboard/ai_assistant.py
Bharat Air AI Assistant (Gemini-powered) dashboard page.
"""

import streamlit as st

from ai.pollution_assistant import ask, summarise_city, explain_pollutant
from data.storage import get_cities, get_pollutants
from config.constants import KNOWN_POLLUTANTS
from config.settings import has_gemini_key


EXAMPLE_QUESTIONS = [
    "What is the current air quality situation in Delhi?",
    "Which city has the highest PM2.5 levels?",
    "Compare Delhi and Mumbai pollution levels.",
    "Explain what PM2.5 is in simple language.",
    "What precautions should I take during poor air quality?",
    "Which pollutant is most concerning right now?",
    "Summarize the latest pollution trend.",
    "What does a PM10 reading of 200 µg/m³ mean?",
]


def render():
    st.header("🤖 Bharat Air AI Assistant")
    st.caption(
        "Powered by Google Gemini. The assistant uses actual CPCB data collected by "
        "this application as its factual context — it will not invent readings."
    )

    if not has_gemini_key():
        st.error(
            "⚠️ Gemini API key is not configured. "
            "Please set `GEMINI_API_KEY` in your `.env` file to use the AI assistant."
        )
        return

    # ── Chat Interface ────────────────────────────────────────────────────────
    # Initialise chat history in session state
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    # City context filter
    cities = get_cities()
    col1, col2 = st.columns([2, 1])
    with col2:
        city_ctx = st.selectbox(
            "City context (optional)",
            ["All Cities"] + cities,
            help="Provides city-specific data context to the AI.",
        )
        city_filter = None if city_ctx == "All Cities" else city_ctx

    # Example questions
    with col1:
        st.markdown("**💡 Example questions:**")
        for q in EXAMPLE_QUESTIONS[:4]:
            if st.button(q, key=f"eq_{q[:30]}"):
                st.session_state.pending_question = q

    st.divider()

    # Display chat history
    for msg in st.session_state.chat_history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    # Input
    prompt = st.chat_input("Ask about air quality in India…")

    # Also handle example question button clicks
    if "pending_question" in st.session_state:
        prompt = st.session_state.pop("pending_question")

    if prompt:
        # Display user message
        with st.chat_message("user"):
            st.markdown(prompt)
        st.session_state.chat_history.append({"role": "user", "content": prompt})

        # Generate response
        with st.chat_message("assistant"):
            with st.spinner("Thinking…"):
                response = ask(prompt, city_filter=city_filter)
            st.markdown(response)
        st.session_state.chat_history.append({"role": "assistant", "content": response})

    # ── Quick Actions ─────────────────────────────────────────────────────────
    st.divider()
    st.subheader("⚡ Quick AI Actions")

    col_a, col_b = st.columns(2)

    with col_a:
        st.markdown("**🏙️ City Summary**")
        sum_city = st.selectbox("Choose a city", cities or ["No data"], key="sum_city")
        if st.button("Generate City Summary", key="btn_city_sum"):
            if sum_city and cities:
                with st.spinner(f"Generating summary for {sum_city}…"):
                    summary = summarise_city(sum_city)
                st.info(summary)

    with col_b:
        st.markdown("**🧪 Explain a Pollutant**")
        pollutants = get_pollutants()
        pol_opts = pollutants if pollutants else list(KNOWN_POLLUTANTS.keys())
        sel_pol = st.selectbox(
            "Pollutant",
            pol_opts,
            format_func=lambda p: KNOWN_POLLUTANTS.get(p, {}).get("name", p.upper()),
            key="exp_pol",
        )
        if st.button("Explain Pollutant", key="btn_exp_pol"):
            with st.spinner(f"Explaining {sel_pol.upper()}…"):
                explanation = explain_pollutant(sel_pol)
            st.info(explanation)

    # Clear history
    if st.button("🗑️ Clear Chat History"):
        st.session_state.chat_history = []
        st.rerun()
