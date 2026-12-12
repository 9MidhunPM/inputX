// Self-contained Wayland receiver. Observe only test inputs in this surface.
#include <SDL3/SDL.h>
#include <stdio.h>
int main(void) {
    if (!SDL_Init(SDL_INIT_VIDEO)) return 2;
    SDL_Window *win = SDL_CreateWindow("InputX release check", 480, 150, 0);
    if (!win) return 3;
    SDL_Renderer *r = SDL_CreateRenderer(win, "software");
    if (!r) return 4;
    SDL_SetRenderDrawColor(r, 20, 34, 42, 255);
    SDL_RenderClear(r);
    SDL_SetRenderDrawColor(r, 188, 255, 227, 255);
    SDL_RenderDebugText(r, 22, 50, "InputX   /   Testing W release in this window only");
    SDL_RenderPresent(r);
    SDL_Event e;
    unsigned int repeats = 0;
    while (SDL_GetTicks() < 10000) {
        if (!SDL_WaitEventTimeout(&e, 100)) continue;
        if (e.type == SDL_EVENT_QUIT) break;
        if (e.type != SDL_EVENT_KEY_UP && e.type != SDL_EVENT_KEY_DOWN) continue;
        if (e.key.scancode == SDL_SCANCODE_W && e.key.repeat) {
            ++repeats;
            if (repeats == 1000) { puts("repeat flood"); fflush(stdout); }
            continue;
        }
        if (e.key.scancode == SDL_SCANCODE_W) {
            if (e.type == SDL_EVENT_KEY_DOWN) repeats = 0;
            puts(e.type == SDL_EVENT_KEY_UP ? "up" : "down");
        } else if (e.key.scancode == SDL_SCANCODE_ESCAPE && !e.key.repeat)
            puts(e.type == SDL_EVENT_KEY_UP ? "esc-up" : "esc-down");
        fflush(stdout);
    }
    SDL_DestroyRenderer(r);
    SDL_DestroyWindow(win);
    SDL_Quit();
    return 0;
}
