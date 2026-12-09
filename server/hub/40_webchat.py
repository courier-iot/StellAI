# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ----------------------------------------------------------------------------- desktop web chat
# The page is kept in server/webchat/ (page.html, style.css, NN_*.js); build_hub.py joins it and puts it here.
WEBCHAT_HTML = EMBED("webchat.html")  # end of web chat  (build_hub.py puts webchat.html here)


