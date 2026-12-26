# Regular [user@host cwd]$ prompt for login shells.  Also export ENV so
# interactive BusyBox ash shells started from this session read /etc/ashrc.
PS1='[\u@\h \W]\$ '
export ENV=/etc/ashrc
