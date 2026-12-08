/* clip.h: short MP4 clips of the H.264 sub stream for the notifications (clip.c) */
#ifndef TC100_CLIP_H
#define TC100_CLIP_H
#include <stdint.h>

/* often (it throttles itself): picks up a request. Returns, when a clip starts now, the longest pre-roll it takes in
 * 90 kHz ticks: the caller then hands it the GOP cache of the sub stream (clip_frame) when the cache starts at an IDR
 * and spans less than that, or asks the encoder for an IDR otherwise. 0 = no clip starts.
 * usable: the sub stream is on and H.264 (a clip of anything else is refused) */
uint32_t clip_scan(uint64_t now_ms, int usable);
int clip_wants(void);	/* a clip is being collected: the sub stream has to be encoded */
/* one access unit of the sub stream (Annex B, as the encoder made it), RTP timestamp at 90 kHz; a no-op when idle */
void clip_frame(const unsigned char *d, uint32_t len, uint32_t ts90);

#endif
