#ifndef CF_WIRE_H
#define CF_WIRE_H
#include "guard.h"

enum { FLAG=0x7e, ESC=0x7d, BODY=FRAME_SIZE+2, MAX_WIRE=2*BODY+2 };
typedef struct {
    uint8_t bytes[BODY], used;
    bool inside, escape;
} Receiver;

/* A successful result exposes exactly FRAME_SIZE bytes in bytes[] until next input. */
bool wire_feed(Receiver *r, uint8_t b);
unsigned wire_pack(const uint8_t data[FRAME_SIZE], uint8_t out[MAX_WIRE]);
#endif
