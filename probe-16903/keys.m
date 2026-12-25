#import <AppKit/AppKit.h>
#import <Metal/Metal.h>
#import <QuartzCore/QuartzCore.h>
#import <objc/runtime.h>
#include <sys/time.h>
static FILE *gLog;
static double Now(void) { struct timeval t; gettimeofday(&t, NULL); return t.tv_sec * 1000.0 + t.tv_usec / 1000.0; }
static double Wall(double host) { return Now() - (CACurrentMediaTime() - host) * 1000.0; }
static void Log(NSString *text) { fprintf(gLog, "%s\n", text.UTF8String); fflush(gLog); }
static void (*gSend)(NSApplication *, SEL, NSEvent *);
static void Send(NSApplication *self, SEL sel, NSEvent *event) {
  BOOL key = event.type == NSEventTypeKeyDown;
  double start = Now();
  if (key) Log([NSString stringWithFormat:@"KEY %.1f made=%.1f code=%d", start, Wall(event.timestamp), event.keyCode]);
  gSend(self, sel, event);
  if (key) Log([NSString stringWithFormat:@"KEYDONE %.1f took=%.1f", Now(), Now() - start]);
}
static void (*gPresent)(id, SEL);
static void Present(id<CAMetalDrawable> self, SEL sel) {
  double at = Now(); NSUInteger number = self.drawableID; CGSize size = self.layer.drawableSize;
  Log([NSString stringWithFormat:@"PRESENT %.1f id=%lu size=%.0fx%.0f transaction=%d", at, (unsigned long)number, size.width, size.height, self.layer.presentsWithTransaction]);
  [self addPresentedHandler:^(id<MTLDrawable> done) { Log([NSString stringWithFormat:@"PRESENTED %.1f id=%lu glass=%.1f sent=%.1f", Now(), (unsigned long)number, done.presentedTime > 0 ? Wall(done.presentedTime) : 0, at]); }];
  gPresent(self, sel);
}
static id (*gNext)(CAMetalLayer *, SEL);
static id Next(CAMetalLayer *self, SEL sel) {
  double at = Now(); id<CAMetalDrawable> drawable = gNext(self, sel);
  NSUInteger number = drawable.drawableID;
  [drawable addPresentedHandler:^(id<MTLDrawable> done) { Log([NSString stringWithFormat:@"SHOWN %.1f id=%lu glass=%.1f", Now(), (unsigned long)number, done.presentedTime > 0 ? Wall(done.presentedTime) : 0]); }];
  Log([NSString stringWithFormat:@"NEXT %.1f waited=%.1f got=%d", at, Now() - at, drawable != nil]);
  return drawable;
}
static id (*gUpdate)(id, SEL);
static id Update(CAMetalDisplayLinkUpdate *self, SEL sel) {
  id<CAMetalDrawable> drawable = gUpdate(self, sel);
  static NSUInteger last;
  NSUInteger number = drawable.drawableID;
  if (number != last) { last = number; Log([NSString stringWithFormat:@"LINK %.1f id=%lu target=%.1f shown=%.1f", Now(), (unsigned long)number, Wall(self.targetTimestamp), Wall(self.targetPresentationTimestamp)]); }
  return drawable;
}
static void (*gContents)(CALayer *, SEL, id);
static void Contents(CALayer *self, SEL sel, id contents) {
  if (contents && NSThread.isMainThread && self.bounds.size.width > 200) Log([NSString stringWithFormat:@"CONTENTS %.1f %s %.0fx%.0f %s", Now(), object_getClassName(self), self.bounds.size.width, self.bounds.size.height, object_getClassName(contents)]);
  gContents(self, sel, contents);
}
__attribute__((constructor)) static void Start(void) {
  const char *path = getenv("LAYER_LOG");
  if (!path || !(gLog = fopen(path, "a"))) return;
  Log([NSString stringWithFormat:@"START %.1f pid %d", Now(), getpid()]);
  gSend = (void *)method_setImplementation(class_getInstanceMethod(NSApplication.class, @selector(sendEvent:)), (IMP)Send);
  gNext = (void *)method_setImplementation(class_getInstanceMethod(CAMetalLayer.class, @selector(nextDrawable)), (IMP)Next);
  gContents = (void *)method_setImplementation(class_getInstanceMethod(CALayer.class, @selector(setContents:)), (IMP)Contents);
  Method update = class_getInstanceMethod(NSClassFromString(@"CAMetalDisplayLinkUpdate"), @selector(drawable));
  if (update) gUpdate = (void *)method_setImplementation(update, (IMP)Update);
  Class drawable = NSClassFromString(@"CAMetalDrawable");
  Method present = drawable ? class_getInstanceMethod(drawable, @selector(present)) : NULL;
  Log([NSString stringWithFormat:@"DRAWABLE class=%d present=%d", drawable != nil, present != NULL]);
  if (present) gPresent = (void *)method_setImplementation(present, (IMP)Present);
}
