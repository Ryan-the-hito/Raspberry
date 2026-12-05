/* Raspberry's Dock icon while Raspberry is not running (Ryan 2026-11-29: "我还希望做一个 dock icon 可以切换的功能";
 * chose Apple's Dock tile plug-in over changing the installed app's icon).
 *
 * The Dock icon of Raspberry.app is the small Dock shell (raspberry-dock.c), which never stays running — so the
 * picture can only come from here: macOS loads this plug-in (the NSDockTilePlugIn key of the outer Info.plist,
 * Contents/PlugIns/RaspberryDockTile.docktileplugin) in a system process at login, or when Raspberry is put into
 * the Dock, and hands it the tile.
 *
 *   the choice      Actions › Dock icon: "classic" (the app's own icon, drawn by the Dock as always) / "glass"
 *                   (Raspberry_desk2.icns, in this plug-in's Resources). Read at loading from the preferences
 *                   of com.ryanthehito.raspberry, key DockIcon (Raspberry writes it).
 *   a change        the distributed notification "com.ryanthehito.raspberry.dockIcon", object = the choice
 *   loaded at all?  Raspberry posts "….dockTile.ping"; this answers "….dockTile.pong" (no answer = macOS has
 *                   not loaded it yet: Raspberry tells the person to put Raspberry into the Dock again once)
 *
 * Build (pro/dock_shell; make_raspberry_app.sh does the same for the packaged app):
 *   clang -O2 -fobjc-arc -bundle -mmacosx-version-min=15.0 -arch arm64 -arch x86_64 -framework AppKit \
 *         RaspberryDockTile.m -o <plug-in>/Contents/MacOS/RaspberryDockTile
 */
#import <AppKit/AppKit.h>

static NSString *const kDomain = @"com.ryanthehito.raspberry";
static NSString *const kKey = @"DockIcon";
static NSString *const kChanged = @"com.ryanthehito.raspberry.dockIcon";
static NSString *const kPing = @"com.ryanthehito.raspberry.dockTile.ping";
static NSString *const kPong = @"com.ryanthehito.raspberry.dockTile.pong";

@interface RaspberryDockTilePlugIn : NSObject <NSDockTilePlugIn>
@property (strong) NSDockTile *tile;
@property (copy) NSString *style;
@end

@implementation RaspberryDockTilePlugIn

- (void)setDockTile:(NSDockTile *)dockTile {
    NSDistributedNotificationCenter *center = [NSDistributedNotificationCenter defaultCenter];
    [center removeObserver:self];
    self.tile = dockTile;
    if (dockTile == nil)                 /* Raspberry was taken out of the Dock */
        return;
    [center addObserver:self selector:@selector(choiceChanged:) name:kChanged object:nil
         suspensionBehavior:NSNotificationSuspensionBehaviorDeliverImmediately];
    [center addObserver:self selector:@selector(ping:) name:kPing object:nil
         suspensionBehavior:NSNotificationSuspensionBehaviorDeliverImmediately];
    CFPreferencesAppSynchronize((__bridge CFStringRef)kDomain);
    id saved = CFBridgingRelease(CFPreferencesCopyAppValue((__bridge CFStringRef)kKey, (__bridge CFStringRef)kDomain));
    [self show:[saved isKindOfClass:[NSString class]] ? saved : @"classic"];
}

- (void)choiceChanged:(NSNotification *)note {
    NSString *style = [note.object isKindOfClass:[NSString class]] ? note.object : @"classic";
    dispatch_async(dispatch_get_main_queue(), ^{ [self show:style]; });
}

- (void)ping:(NSNotification *)note {
    [[NSDistributedNotificationCenter defaultCenter] postNotificationName:kPong object:nil userInfo:nil
                                                       deliverImmediately:YES];
}

- (void)show:(NSString *)style {
    self.style = style;
    NSDockTile *tile = self.tile;
    if (tile == nil)
        return;
    NSImage *image = nil;
    if ([style isEqualToString:@"glass"])
        image = [[NSBundle bundleForClass:[self class]] imageForResource:@"Raspberry_desk2"];
    if (image == nil) {
        tile.contentView = nil;          /* the app's own icon, drawn by the Dock (its light / dark looks too) */
    } else {
        NSImageView *view = [[NSImageView alloc] initWithFrame:NSMakeRect(0, 0, tile.size.width, tile.size.height)];
        view.image = image;
        view.imageScaling = NSImageScaleProportionallyUpOrDown;
        tile.contentView = view;
    }
    [tile display];
}

@end
