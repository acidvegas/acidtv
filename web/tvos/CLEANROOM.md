# Clean-room record

How the Apple TV style look (`web/tvos/`) is made without any Apple code or assets. Each pull request in the stack adds to this file.

## Sources

Every tvOS fact in the design came from a public page, listed here by address. All were read on 2026-12-18 unless a date is given. A date in brackets is the page's own latest change-log entry or publication date, where it has one.

### Apple Human Interface Guidelines

Base address: https://developer.apple.com/design/human-interface-guidelines/

- HIG-Layout: `layout` (2026-09-09)
- HIG-Focus: `focus-and-selection` (2023-10-24)
- HIG-Typography: `typography` (2025-12-16)
- HIG-TopShelf: `top-shelf` (no change log)
- HIG-Remotes: `remotes` (no change log)
- HIG-AppIcons: `app-icons` (2026-10-28)
- HIG-Images: `images` (2025-12-16)
- HIG-Lockups: `lockups` (no change log)
- HIG-Materials: `materials` (2025-09-09)
- HIG-Color: `color` (2025-12-16)
- HIG-Accessibility: `accessibility` (2025-06-09)
- HIG-TabBars: `tab-bars` (2026-06-08)
- HIG-SplitViews: `split-views` (2025-06-09)
- HIG-Lists: `lists-and-tables` (2023-06-21)
- HIG-Alerts: `alerts` (2024-02-02)
- HIG-Keyboards: `virtual-keyboards` (2025-06-09)
- HIG-SearchFields: `search-fields` (2026-06-08)
- HIG-DigitEntry: `digit-entry-views`
- HIG-Video: `playing-video` (2023-09-12)
- HIG-Audio: `playing-audio` (2023-06-21)
- HIG-SFSymbols: `sf-symbols` (2025-07-28)
- Also read, with nothing tvOS-specific beyond "no additional considerations": `designing-for-tvos`, `motion`, `buttons`, `sidebars`, `collections`, `searching`, `dark-mode`, `icons`, `feedback`, `loading`, `launching`, `onboarding`, `branding`, `page-controls`, `image-views`, `text-fields`, `playing-haptics`, `live-viewing-apps`.

### Archived Apple pages (Internet Archive)

- HIG-AppIcon-2021: `https://web.archive.org/web/20210512175734/https://developer.apple.com/design/human-interface-guidelines/tvos/icons-and-images/app-icon/`
- HIG-AppIcons-2025: `https://web.archive.org/web/20250422012110/https://developer.apple.com/tutorials/data/design/human-interface-guidelines/app-icons.json`

### Apple developer documentation

Base address: https://developer.apple.com/documentation/

- Doc-FocusCoordinator: `uikit/uifocusanimationcoordinator`
- Doc-FocusContext: `uikit/uifocusanimationcontext` and `/duration`
- Doc-AboutFocus: `uikit/about-focus-interactions-for-apple-tv`
- Doc-MovementHint: `uikit/uifocusmovementhint` and its five properties; `uikit/uifocusitem/didhintfocusmovement(_:)`
- Doc-AdjustsImage: `uikit/uiimageview/adjustsimagewhenancestorfocused`; also `focusedframeguide`, `overlaycontentview`, `masksfocuseffecttocontents`
- Doc-FocusSound: `uikit/uifocussoundidentifier`, `uikit/uifocussystem/register(_:forsoundidentifier:)`, `uikit/uifocusenvironment/soundidentifierforfocusupdate(in:)`
- Doc-PressType: `uikit/uipress/presstype`
- Doc-RowHeight: `uikit/uitableview/rowheight`
- Doc-Lockup: `tvuikit/tvlockupview`, `tvuikit/tvlockupview/focussizeincrease`, `tvuikit/tvposterview`, `tvuikit/tvcardview`, `tvuikit/tvmonogramview`, `tvuikit/tvlockupheaderfooterview`
- Doc-CaptionMotion: `tvuikit/tvcaptionbuttonview` and `/motiondirection`
- Doc-FullScreenLayout: `tvuikit/tvcollectionviewfullscreenlayout` and `/cornerradius`, `/maskinset`, `/maskamount`, `/interitemspacing`, `/parallaxfactor`
- Doc-DigitEntry: `tvuikit/tvdigitentryviewcontroller`
- Doc-HoverHighlight: `swiftui/hovereffect/highlight`
- Doc-Card: `swiftui/primitivebuttonstyle/card`, `swiftui/cardbuttonstyle`
- Doc-MediaCatalog: `swiftui/creating-a-tvos-media-catalog-app-in-swiftui` (tvOS 18 sample, WWDC24 session 10207)
- Doc-GlassEffect: `swiftui/view/glasseffect(_:in:)`, `swiftui/glass`, `uikit/uiglasseffect`
- Doc-ApplyLG: `swiftui/applying-liquid-glass-to-custom-views`
- Doc-AdoptLG: `technologyoverviews/adopting-liquid-glass`
- Doc-TopShelf: `tvservices/tvtopshelfcarouselcontent`, `tvservices/tvtopshelfsectionedcontent`, `tvservices/tvtopshelfsectioneditem/imageshape-swift.enum`
- Doc-IconConfig: `xcode/configuring-your-app-icon`

### Apple WWDC videos

Base address: https://developer.apple.com/videos/play/

- WWDC25-219: `wwdc2025/219/` Meet Liquid Glass (2025-06)
- WWDC25-356: `wwdc2025/356/` Get to know the new design system (2025-06)
- WWDC24-10207: `wwdc2024/10207/` Migrate your TVML app to SwiftUI (2024-06)
- WWDC20-10042: `wwdc2020/10042/` Build SwiftUI apps for tvOS (2020-06): the card button "creates a platter that raises and looks highlighted when it's focused" and "adds directional movement ... when you drag on the Siri Remote" (1:19)
- WWDC17-224: Focus Interaction in tvOS 11, transcript at `https://nonstrict.eu/wwdcindex/wwdc2017/224/` (third party)

### Apple TV 4K User Guide, tvOS 27

Base address: https://support.apple.com/guide/tv/

- UG-WhatsNew: `whats-new-in-tvos-27-atvb457e13ae`
- UG-Buttons: `button-overview-atvb39128c4f`
- UG-Navigate: `navigate-apple-tv-4k-atvbe55a4b4e`
- UG-Appearance: `change-appearance-settings-atvb46af4f11`
- UG-Rearrange: `rearrange-apps-on-the-home-screen-atvbad14dc6a`
- UG-Switch: `switch-between-apps-atvbbcec4f4e`
- UG-CC: `navigate-control-center-atvb0a416871`
- UG-CCTabs: `tab-icons-in-control-center-atvbb4191d31`
- UG-CCStatus: `status-icons-in-control-center-atvbfa51f3a5`
- UG-CCGeneral: `adjust-general-settings-atvb18c04fc0`
- UG-SaverUse: `activate-or-change-the-screen-saver-atvb6bd6a97d`
- UG-SaverSettings: `adjust-screen-saver-settings-atvbfa999b99`
- UG-SaverSetup: `set-up-screen-savers-atvbfa799b87`
- UG-RemoteSettings: `adjust-remote-settings-atvb267f9798`
- UG-iPhoneRemote: `iphone-ipad-apple-watch-a-remote-atvb701cadc1`
- UG-MusicPlayback: `control-music-playback-atvbef12564e`
- UG-Audio: `change-audio-settings-atvba773c3c9`
- UG-EnterText: `enter-text-atvb2ae48ba6`
- UG-Search: `search-atvb8f84a271`
- UG-Power: `turn-apple-tv-4k-on-or-off-atvb7a7550e3`
- UG-ReduceMotion: `reduce-screen-motion-atvb1f949820`

### Apple support and legal

- KB-Savers: `https://support.apple.com/en-us/106002` (2025-10-22)
- KB-Remote3: `https://support.apple.com/en-us/111844` (Siri Remote 3rd generation, 2022)
- KB-Remote4: `https://support.apple.com/en-us/149440` (Siri Remote 4th generation, 2026)
- Newsroom-26: `https://www.apple.com/newsroom/2025/06/apple-tv-brings-a-beautiful-redesign-and-enhanced-home-entertainment-experience/` (2025-06-09)
- Lic-Fonts: `https://developer.apple.com/fonts/`
- Lic-ADR: `https://developer.apple.com/support/downloads/terms/apple-design-resources/Apple-Design-Resources-License-20230621-English.pdf` (2023-06-21)
- Lic-tvOS27: `https://www.apple.com/legal/sla/docs/tvOS27.pdf` (2026)
- TM-List: `https://www.apple.com/legal/intellectual-property/trademark/appletmlist.html`
- TM-Guide: `https://www.apple.com/legal/intellectual-property/guidelinesfor3rdparties.html`

### Third parties

- 9to5-27: `https://9to5mac.com/2026/09/14/tvos-27-available-now-for-apple-tv-4k-heres-everything-new/` (2026-09-14)
- 9to5-272: `https://9to5mac.com/2026/10/26/tvos-27-2-just-launched-for-apple-tv-4k-heres-whats-new/` (2026-10-26)
- MR-27notes: `https://www.macrumors.com/2026/09/25/tvos-27-release-notes/` (2026-09-25)
- 9to5-26: `https://9to5mac.com/2025/09/15/apple-releases-tvos-26-software-update-for-apple-tv-heres-whats-new/` (2025-09-15)
- Lic-SFFont: `https://scancode-licensedb.aboutcode.org/san-francisco-font.html` (licence text, 2016 era)
- RN-tvOS: `https://unpkg.com/react-native-tvos@0.85.3-0/types/public/ReactNativeTVTypes.d.ts` (lines 210-219) and `https://cdn.jsdelivr.net/npm/react-native-coocaatv@0.63.5/React/Views/RCTTVView.m` (lines 32-40, 141-197, 204)
- PGS-ParallaxView: `https://github.com/PGSSoft/ParallaxView` (`Sources/Other/ParallaxMotionEffect.swift` lines 18-30; `Sources/Extensions/ParallaxableView+Extensions.swift` lines 81-83)
- atvImg: `https://github.com/drewwilson/atvImg` (`atvImg.js` lines 120, 165-194; `atvImg.css`)
- Apple Developer Forums: `https://developer.apple.com/forums/thread/22150` (Oct 2015), `https://developer.apple.com/forums/thread/48813` (Jun 2016)
- devsign.co: `https://devsign.co/notes/custom-focus-effects-in-tvos` (2016-03-01)

## Observation

An Apple TV HD on tvOS 26.6.1 was used for observation only: looking at it and, later, filming it. No footage has been filmed yet. Nothing was installed on it, copied from it or read out of it, and no device identifiers are kept. Footage never goes in git. Anything measured from it will be written down here as a number, with the date.

## What was never done

- No Apple file was downloaded: no fonts, icons, logos, templates, Aerial videos or sounds. None of them are in this repository.
- Nothing was decompiled or extracted from tvOS, an app or an update file.
- One attempt to take screenshots over USB failed. It was not repeated.
- The Siri Remote protocol was taken from the SiriRemote-Linux README only. That repository has no licence, so none of its code was read, copied or downloaded.

## Trademark notes

In plain words, from Apple's trademark guidelines for third parties and its human interface guidelines (the addresses are in the list above):

- Logo takeoffs: Apple's guidelines say nobody else may use a variation, takeoff or abbreviation of an Apple logo or trademark for any purpose, and that includes an image of a real apple.
- The name: a word mark may be used to say what a product works with ("runs on", "for use with", "compatible with"), as long as it is not part of the product's own name, is less prominent, and does not suggest Apple approves of it.
- Trade dress: nobody may imitate Apple's distinctive packaging, web site design, logos or typefaces.
- Apple's fonts, design templates, icons and software are licensed for Apple platforms only, and may not be embedded in or shipped with other software.

What this project does about it:

- The theme keeps the label upstream gave it, and the README calls it "Apple TV style". It borrows layout and feel only.
- No Apple font, icon, logo, hardware image or video is used.
- The one named exception is a parody pear logo: OpenClipart, through freesvg (29712), released under CC0. It is the boot logo only. It arrives with the boot screen, and its licence is listed in `SOURCES.md`.
