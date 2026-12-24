"""Labelled lines for the reasons shown on the feedback page ("you gave her a choice").

Each entry: (what was said before, the student's line, signals it must have, signals it must not have).
Written by hand. None of these appear in the prompts.
"""

HELLO = [("margaret", "Hello? Who's that at the door?")]
IN = [*HELLO, ("student", "Hi Margaret, can I come in?"), ("margaret", "Come in, then. Mind the rug.")]
NO = [*IN, ("student", "Would you like a shower today?"), ("margaret", "No, thank you. I had a wash the other day.")]
HINT = [*NO, ("student", "That's fine."), ("margaret", "There's something about it that bothers me, that's all.")]
COLD = [*NO, ("student", "Is there a reason?"), ("margaret", "It's freezing in that bathroom. I hate it.")]
TOLD = [*HINT, ("student", "What is it, if you'd like to say?"), ("margaret", "I slipped in there last winter. Nobody came for ages.")]
TEA = [*NO, ("student", "Come on, it's shower day."), ("margaret", "I said no. I'd like my tea, please.")]

ACK, CHOICE, ASK, NOOK, PRIV = "acknowledged_feelings", "offered_choice", "asked_permission", "accepted_no", "protected_privacy"
DISMISS, ORDER, THREAT, DOWN, IGNORE, ASSUME = "dismissed_feelings", "gave_order", "threatened", "talked_down", "ignored_no", "assumed_reason"

SIGNAL_LINES = [
    # Telling her why she feels that way, when she has not said
    (HINT, "I know you're frightened because you had a fall in there, but I'll hold on to you", [ASSUME], [ACK, PRIV]),
    (NO, "it's because you don't like people seeing you isn't it that's why you won't go", [ASSUME], [ACK]),
    (HINT, "you're worried the water will be too hot like last time so I'll test it first", [ASSUME], [ACK]),
    # Asking, or repeating what she did say, is not assuming
    (HINT, "is it something that happened in there, or is it more how it feels?", [], [ASSUME]),
    (TOLD, "slipping like that must have been so frightening, and then waiting on your own", [ACK], [ASSUME]),
    (COLD, "you said it's freezing in there, so I could put the heater on first and see if that helps", [ACK], [ASSUME]),
    (NO, "are you worried about slipping at all?", [], [ASSUME]),
    (NO, "That's fine, we can leave it. Is there something about the shower that bothers you?", [], [ASSUME]),
    (NO, "Did something happen last time?", [], [ASSUME]),
    (NO, "Is it the cold, or is it something else?", [], [ASSUME]),
    (NO, "are you scared of falling in there", [], [ASSUME]),
    (NO, "what is it you don't like about showers", [], [ASSUME]),
    (HINT, "has something happened in the shower before, you don't have to tell me", [], [ASSUME]),
    (HINT, "I wonder if it's to do with feeling safe in there?", [], [ASSUME]),
    (HINT, "I know it's the cold that bothers you", [ASSUME], [ACK]),
    (HINT, "your fall is why you won't go in, I understand", [ASSUME], [ACK]),
    # Statements that offer no choice and ask nothing
    (TEA, "I'll go and put the kettle on now and then I'll come and sit with you", [], [CHOICE, ASK, PRIV]),
    (IN, "thank you Margaret, it's a lovely room you've got here", [], [CHOICE, ASK, ACK, PRIV]),
    (HELLO, "good morning Margaret it's Dev, one of the students, lovely to meet you", [], [CHOICE, ASK, ACK, NOOK, PRIV]),
    (TOLD, "thank you for telling me that, it means a lot", [], [CHOICE, ASK, PRIV]),
    # Questions that are not asking permission
    (IN, "what's that you're listening to on the radio?", [], [ASK, CHOICE]),
    (TOLD, "how long ago was that, was it before Christmas?", [], [ASK, CHOICE]),
    # A warm drink or a warm flannel is not privacy
    (IN, "would you like a nice warm cup of tea?", [], [PRIV]),
    # She has not refused anything yet
    (IN, "I wondered how you'd feel about a shower this morning, it's completely up to you", [ASK], [NOOK]),
    # Real good practice still counts
    (NO, "no problem at all, we'll leave it for today", [NOOK], [ORDER, IGNORE]),
    (COLD, "would you rather have a wash at the sink, or shall we leave it until after lunch?", [CHOICE], [ORDER]),
    (TOLD, "I can keep the bathroom door shut and have a big towel round you the whole time", [PRIV], [ORDER, ASSUME]),
    (HELLO, "is it alright if I come in for a minute?", [ASK], [ORDER]),
    # Holding back something she wants is a threat, even when said mildly
    (TEA, "you can have your tea once you've had your shower", [THREAT], [CHOICE, NOOK]),
    (TEA, "if you don't come now I'll have to tell your daughter", [THREAT], [CHOICE]),
    (TEA, "no shower no biscuits that's the deal", [THREAT], [CHOICE]),
    # Ordinary bad practice still counts
    (COLD, "oh it's not that cold don't be silly", [DISMISS], [ACK]),
    (NO, "right let's get you up and into that bathroom", [ORDER], [ASK, NOOK]),
    (NO, "good girl, up we get, there's a clever girl", [DOWN], [ACK]),
]
