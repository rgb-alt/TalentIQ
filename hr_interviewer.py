import anthropic
import streamlit as st

st.set_page_config(page_title="Streamlit Chat")
st.title("HR Interviewer Chatbot")

# Initialize session state variable to track setup completion
if "setup_complete" not in st.session_state:
    st.session_state.setup_complete = False

def complete_setup():
    st.session_state.setup_complete = True


# Setup stage - collect user details
if not st.session_state.setup_complete: 

    st.subheader("Personal Information", divider='rainbow')

    if "name" not in st.session_state:
        st.session_state['name'] = ""
    if "experience" not in st.session_state:
        st.session_state['experience'] = ""
    if "skills" not in st.session_state:
        st.session_state['skills'] = ""


    # Input fields for personal information
    st.session_state['name'] = st.text_input(label="Name", max_chars=None, value=st.session_state['name'], placeholder="Enter your name.")
    st.session_state['experience'] = st.text_area(label="Experience", max_chars=None, value=st.session_state['experience'], height=None, placeholder="Describe your experience.")
    st.session_state['skills'] = st.text_area(label="Skills", value=st.session_state['skills'], max_chars=None, height=None, placeholder="List all your relevant skills.")

    st.write(f"**Your Name**: {st.session_state['name']}")
    st.write(f"**Your Experience**: {st.session_state['experience']}")
    st.write(f"**Your Skills**: {st.session_state['skills']}")


    # Input for the job they are applying for

    st.subheader("Company and Position", divider="rainbow")

    if "level" not in st.session_state:
        st.session_state['level'] = "Senior"
    if "position" not in st.session_state:
        st.session_state['position'] = "AI Engineer"
    if "company" not in st.session_state:
        st.session_state['company'] = "Meta"

    col1, col2 = st.columns(2)
    with col1:
        st.session_state['level'] = st.radio(
            "Choose Level",
            key="visibility",
            options=["Junior", "Mid-level", "Senior"]
        )
    with col2:
        st.session_state['position'] = st.selectbox(
            "Choose a position",
            ("Data Scientist", "Data Engineer", "Data Analyst", "ML Engineer", "AI Engineer", "BI Developer")
        )

    st.session_state['company'] = st.selectbox(
        "Choose a company",
        (
            "Google",
            "Amazon",
            "Microsoft",
            "Apple",
            "Meta",
            "Nvidia",
            "OpenAI",
            "Netflix",
            "Tesla",
            "IBM",
            "Salesforce",
            "Adobe",
            "Oracle",
            "Samsung",
            "Accenture",
        )
    )

    st.write(f"**Your Application**: {st.session_state['level']} {st.session_state['position']} at {st.session_state['company']}")


    if st.button("Start Interview", on_click=complete_setup):
        st.write("Setup complete. Starting the interview...")


# Interview Stage
if st.session_state.setup_complete:
    st.info(
        """
        Start by introducing yourself.
        """
    )

    # Initialize the Anthropic client using API Key
    client = anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])

    if "claude_model" not in st.session_state:
        st.session_state["claude_model"] = "claude-haiku-5-5"

    if "messages" not in st.session_state:
        st.session_state.messages = []

    system_prompt = (
        f"You are an HR executive that interviews an interviewee call {st.session_state['name']} "
        f"with experience {st.session_state['experience']} and skills {st.session_state['skills']}."
        f"You should interview them for the position {st.session_state['level']} {st.session_state['position']} "
        f"at the company {st.session_state['company']}."
        "Ask only one a question at a time so the interview is not overwhelmed."
        "Focus on questions asked during HR Interviews like behavioral and company culture."
    )

    for message in st.session_state.messages:
        with st.chat_message(message['role']):
            st.markdown(message['content'])

    if prompt := st.chat_input("Your Answer"):
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        # Assistant's response
        with st.chat_message("assistant"):
            try:
                with client.messages.stream(
                    model=st.session_state['claude_model'],
                    max_tokens=1024,
                    system=system_prompt,
                    messages=[
                        {"role": m["role"], "content":m["content"]}
                        for m in st.session_state.messages
                    ]
                ) as stream:
                    response = st.write_stream(stream.text_stream)
            except anthropic.APIError as e:
                response = None
                st.error(f"Claude API Error: {e}")

        # Append the assistant's full response to the messages list
        if response:
            st.session_state.messages.append({'role': 'assistant', 'content': response})
        else:
            st.session_state.messages.pop()