"""What the desktop helpers in this folder have in common, kept in one place so a fix lands once.

    app          one copy at a time, and a record of what went wrong
    localserver  the local web server the walls serve their pages from
    wallwindow   the borderless browser windows (pywebview) the walls and the site live in
    win          the black-out covers, as other helpers need to know about them
    appwindow    bring another program's window to the front, or start the program
    registry     every port, every claimed key and every name the helpers find each other by

Standard library only (wallwindow touches a pywebview window it is handed, but does not import pywebview),
Windows only. A helper imports what it needs: `from deskkit import app`.
"""
