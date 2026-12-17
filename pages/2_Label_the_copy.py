"""The hosted app's labelling page: testers score texts here, with no setup."""

import streamlit as st

from evals.label_app import main

st.set_page_config(page_title="Label the copy", layout="centered")
main()
