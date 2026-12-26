"""TempestTrack: a local library and tracker for anime, manga, TV shows and movies."""

APP_NAME = "TempestTrack"
# The name until 1.8. The data folder keeps it, because TempestPlayer and TempestRead look for it there. So does the
# lock against two copies, because an old copy may still be around and would open the same library.
FORMER_NAME = "TempestWatch"
__version__ = "1.10.0"
