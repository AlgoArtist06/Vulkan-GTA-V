#ifndef GTA_MOVIE_DECODER_H
#define GTA_MOVIE_DECODER_H
#include <stddef.h>
#include <stdint.h>

typedef struct GtaMovieDecoder GtaMovieDecoder;
struct AAssetManager;
typedef void (*GtaMovieNotify)(void *,GtaMovieDecoder *);
typedef struct {
  uint32_t width, height;
  uint64_t frame_serial;
  int64_t duration_us, position_us, frame_pts_us;
  uint64_t audio_frames;
  int has_audio;
  int ready, playing, finished, failed;
  char error[192];
} GtaMovieStatus;

/* The clips are uncompressed assets of the APK, movies/<name>.mp4, and are played from there. */
void gta_movie_assets(struct AAssetManager *);
/* Returns a descriptor of the APK, which the caller closes, and the clip's place in it; or -1. */
int gta_movie_source(const char *asset, int64_t *start, int64_t *length);

/* Owns one bounded native decoder worker. Opening is asynchronous. The caller
 * must close it before its session is destroyed. No guest pointers are retained. */
GtaMovieDecoder *gta_movie_decoder_open(const char *asset);
void gta_movie_decoder_control(GtaMovieDecoder *, int playing, int loop, int64_t seek_us);
void gta_movie_decoder_volume(GtaMovieDecoder *, float left, float right);
/* Called outside decoder locks on progress. Clear ownership only after close. */
void gta_movie_decoder_notify(GtaMovieDecoder *,GtaMovieNotify,void *);
void gta_movie_decoder_status(GtaMovieDecoder *, GtaMovieStatus *);
/* Returns 1 for a new frame, 0 if unchanged/not ready, -1 for a short buffer. */
int gta_movie_decoder_copy(GtaMovieDecoder *, uint8_t *rgba, size_t capacity, uint64_t *serial);
void gta_movie_decoder_close(GtaMovieDecoder *);
#endif
