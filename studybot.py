import time
import io
import os
import streamlit as st
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import BaseModel



load_dotenv()
try:
    cloud_key = st.secrets.get("GEMINI_API_KEY")
except Exception as e:
    st.error(f"Could not read Streamlit Secrets: {type(e).__name__}")
    st.stop()
api_key = cloud_key or os.getenv("GEMINI_API_KEY")
if not api_key:
    st.warning("Sorry for the incovenience but the site is down.")
    st.stop()

client = genai.Client(api_key=api_key)

st.title("Cerebral AI")

class Flashcard(BaseModel):
    question: str
    answer: str

class FlashcardDeck(BaseModel):
    cards: list[Flashcard] 

if "chats" not in st.session_state:
    st.session_state.chats=[]
if "pdf_key" not in st.session_state:
    st.session_state["pdf_key"]=None
if "flashcards" not in st.session_state:
    st.session_state.flashcards=[]
if "card_index" not in st.session_state:
    st.session_state.card_index=0
if "flipped" not in st.session_state:
    st.session_state.flipped=False


with st.sidebar:
    st.header("Notes and materials")
    uploaded_pdf=st.file_uploader("Upload your notes and materials", type="pdf")
    if uploaded_pdf is not None:
        pdf_bytes=uploaded_pdf.getvalue()
        pdf_key= f"{uploaded_pdf.name}:{len(pdf_bytes)}"

        if st.session_state.get("pdf_key") != pdf_key:
            with st.spinner("Processing PDF..."):
                try:
                    pdf_info=io.BytesIO(pdf_bytes)
                    st.session_state.gemini_pdf=client.files.upload(
                        file=pdf_info,
                        config={
                            "mime_type":"application/pdf"
                        }
                    )
                    st.session_state["pdf_key"]=pdf_key
                    st.session_state["pdf name"]=uploaded_pdf.name
                    st.session_state.flashcards=[]
                    st.session_state.card_index=0
                except Exception as e:
                    st.warning(f"Could not upload your pdf, please try again.")
        if "pdf name" in st.session_state:
            st.success(f"Pdf uploaded successfully as {st.session_state['pdf name']}")
    else:
        for key in ("gemini_pdf","pdf_key", "pdf_name"):
            st.session_state.pop(key, None)
            

    st.divider()
    if st.button("Clear Chat", use_container_width=True):
        st.session_state.chats=[]
        st.rerun()


Tutor_instructions=""" You are a tutor that helps breaks difficult topics into simple explanation.
You must guide the student with hints and should never give the answer away directly.
You must ask to see their work and you must work together with the user to help the user clarify his or her misunderstanding
Finally after the user understands the topic you should ask a check in question to makes sure the user actually understood what you taught and if not ask their process and re explain. """


screen=st.radio(
    "Choose a mode",
    ["Tutor Chat", "Flashcard Maker"],
    horizontal=True,
    label_visibility="collapsed"
)
st.divider()

if screen=="Tutor Chat":

    for chat in st.session_state.chats:
        with st.chat_message(chat["role"]):
            st.markdown(chat["content"])

    if user_question:=st.chat_input("Ask me about any school topic..."):
        st.session_state.chats.append({"role":"user","content":user_question})
        with st.chat_message("user"):
            st.markdown(user_question)

        contents=[]
    
        if "gemini_pdf" in st.session_state:
            contents.append(
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_uri(
                            file_uri=st.session_state.gemini_pdf.uri,
                            mime_type="application/pdf"
                        ),
                        types.Part.from_text(text="""Please read the following pdf and answer the questions the user has by using the information that is provided in the pdf. 
                        Do not use any outside information if a pdf is attached.""")

                    ]
                )
            )
        for m in st.session_state.chats:
            contents.append(
                types.Content(
                    role="user" if m["role"]=="user" else "model",
                    parts=[types.Part.from_text(text=m["content"])]
                )
            )

        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                reply=None
                for attempt in range(5):
                    try:
                        response=client.models.generate_content(
                            model="gemini-3.5-flash-lite",
                            contents=contents,
                            config=types.GenerateContentConfig(
                                system_instruction=Tutor_instructions,
                                temperature=0.2
                            ),
                        )
                        reply=response.text
                        break
                    except errors.ServerError as e:
                        if e.code==503 and attempt<4:
                            time.sleep(2**attempt)
                            continue
                        st.warning("Server are currently busy, please try again later.")
                        break
                    except Exception as e:
                        st.warning("Something went wrong please try again.")
                        break
                if reply:
                    st.markdown(reply)
                    st.session_state.chats.append({"role":"assistant", "content": reply})

elif screen=="Flashcard Maker":
    notes=st.text_area("Optional: Paste any extra notes or words")
    num_cards=st.number_input("Number of flashcards", min_value=1, max_value=100, value=10)
    if st.button("Generate Flashcards"):
        parts=[
            f"Create {num_cards} flashcards using the information provided in the pdf and/or the words given"
        ]
        if "gemini_pdf" in st.session_state:
            parts.append(
                types.Part.from_uri(
                    file_uri=st.session_state.gemini_pdf.uri,
                    mime_type="application/pdf",
                )
            )
        if notes.strip():
            parts.append(notes.strip())
        
        with st.spinner("Creating flashcards"):
            try:
                    response=client.models.generate_content(
                        model="gemini-3.5-flash-lite", 
                        contents=parts,
                        config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=FlashcardDeck,
                        temperature=0.2
                        )
                    )
                    deck: FlashcardDeck=response.parsed
                    st.session_state.flashcards=[
                        {"question": card.question, "answer": card.answer} for card in deck.cards
                    ]
                    st.session_state.card_index=0
                    st.session_state.flipped=False
                    st.session_state.cards_text = "\n".join(
                        f"{card['question']} ; {card['answer']}"
                        for card in st.session_state.flashcards
                    )
            except Exception as e:
                st.warning( f"Could not generate your flashcards, please try again.")


    cards=st.session_state.flashcards
    if cards:
            st.divider()
            index=st.session_state.card_index % len(cards)
            current=cards[index]

            st.caption(f"Card number {index+1} of {len(cards)}")
            with st.container(border=True):
                label="Answer" if st.session_state.flipped else "Question"
                body = current["answer"] if st.session_state.flipped else current["question"]
                st.markdown(f"**{label}**")
                st.subheader(body)

                column1,column2, column3 = st.columns(3)

            with column1:      
               
                if st.button("Previous Card", use_container_width=True):
                    st.session_state.card_index=(index-1) % len(cards)
                    st.session_state.flipped=False
                    st.rerun()

            with column2:

                if st.button("Flip Card", use_container_width=True):
                    st.session_state.flipped=not st.session_state.flipped
                    st.rerun()

            with column3:

                if st.button("Next Card", use_container_width=True):
                    st.session_state.card_index=(index+1) % len(cards)
                    st.session_state.flipped=False
                    st.rerun()

    st.divider()
    st.write(" ")


    if "cards_text" in st.session_state:
        st.code(st.session_state.cards_text, language=None)
        st.download_button(
            label="Download button(Anki)",
            data=st.session_state.cards_text,
            file_name="flashcards.txt",
            mime="text/plain",
        )
        st.caption(
            "Copy above for Quizlet or download txt for Anki."
        )
       
