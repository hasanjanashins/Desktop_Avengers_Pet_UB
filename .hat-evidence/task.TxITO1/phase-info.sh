case "$P" in
 A) stem=paths; count=4; total=59; target=pet_config.py; prev=prep-after;;
 B) stem=primitives; count=5; total=64; target=pet_animations.py; prev=A-after;;
 C) stem=director; count=6; total=70; target=pet_animations.py; prev=B-after;;
 D) stem=linux; count=3; total=73; target=main.py; prev=C-after;;
 E) stem=mac; count=3; total=76; target=mac_overlay.py; prev=D-after;;
 F) stem=cli; count=7; total=83; target=main.py; prev=E-after;;
 G) stem=count_compat; count=1; total=84; target=main.py; prev=F-after;;
 *) exit 2;;
esac
I='.hat-evidence,.venv,*.pyc,*.egg-info,venv,build-env,mac-env,build,dist,launch.sh,launch.sh.pre-setup,*.spec'
