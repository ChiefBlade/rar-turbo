# RAR Turbo Hybrid – testpaket 1

Endast Kodi 22 RC2 / Piers, privat test. Native VFS och Preindex 0.2.3 är nu i samma tillägg. Windows/Android har nytt addon-versionsnummer 22.0.5.7 men exakt samma native-binärer som .6. iOS använder den iPad-verifierade .8-binären med oförändrat vfs.rar-ID, intern version/ABI 22.0.5 och testmärkningen 22.0.5.8-hybrid1. Detta är inte .10-servervalidering eller en publik release.

## iPad – första prioritet

1. Spara fungerande IPA och separat säkerhetskopia av testappens userdata innan ändring. Om separat Preindex redan finns, avaktivera det först. Kör endast en Kodi-app åt gången.
2. Flytta mappen `RAR-Turbo-22.0.5.8-hybrid1` så att den ligger bredvid den sedan tidigare använda `Kodi-22-RC2-RAR-baseline-test-bonjour.ipa` på Windows-servern. Kör `Skapa-Turbo-22.0.5.8-hybrid1.cmd` (Python 3.11+). Generatorn skriver en ny IPA utan att skriva över gamla filer.
3. Signera den skapade `Kodi-22-RC2-RAR-Turbo-22.0.5.8-hybrid1-test.ipa` med Sideloadly via USB, samma Apple-ID och exakt samma slutliga bundle-ID som testappen. Enable File Sharing. Uppdatera testappen, avinstallera inte den eller ordinarie Kodi.
4. Öppna testappen och kontrollera RAR-uppspelning/spolning först, samt att de nya Preindex-inställningarna finns under RAR archive support. Preindex är AV vid första starten. Kontrollera även värme/idle. Återkom innan fullbibliotekstest eller publicering.

Generatorn återanvänder tidigare .8-paketeringslogik och kontrollerar källbinär/ABI/manifest, paketintegritet och hybridresurser. Den har passerat en simulerad IPA-paketering, men inte körts med din verkliga baseline eller signerats/installerats på iPad ännu.

## Windows-server – första prioritet

- Använd `vfs.rar.turbo-22.0.5.7-hybrid-windows-x64.zip` direkt via Install from zip file i din Kodi 22 RC2-testinstallation, inte det yttre testpaketet. Spara först profilen och tidigare fungerande native- och Preindex-ZIP. Avaktivera separat Preindex, låt stock vfs.rar vara av när Turbo är aktivt, och starta om Kodi efter byte.
- Befintliga native-inställningar och index behåller sitt tilläggs-ID. Preindexs nya inställningar använder ett separat prefix. Det är säkert att börja med worker/full library/publish OFF; gammal Preindex-profil finns kvar.
- Om du vill överföra gamla Preindex-inställningar, använd det bifogade offlineverktyget **före** ny installation (se `Migrering/README.md`); det är inte ett krav för första hybridtestet. Gör ingen full skanning eller automatisk publicering, och inga SQL-/biblioteksändringar.
- Gör först vanlig RAR-läsning/seek och kontrollera status i loggen. Därefter ett bekräftat begränsat Preindex-test (5 poster) med full library och publish av; ta ett steg i taget.

## Android – förberett redan nu

- ARM64: `vfs.rar.turbo-22.0.5.7-hybrid-android-arm64.zip`.
- ARM32: `vfs.rar.turbo-22.0.5.7-hybrid-android-arm32.zip`.
- Välj Kodi-processens faktiska ABI; en 64-bitars CPU kan ha en 32-bitars Kodi. Samma en-provider-regel, backup och begränsat test som Windows. Använd inte en ARM64-ZIP i 32-bitars Kodi.

## Status och säkerhet

Alla tre fristående ZIP:ar är statiskt verifierade: ZIP/CRC, rätt PE/ELF-arkitektur, oförändrade native-binärer och ABI-krav, oförändrad pinned Preindex-kod, worker/full_library/publish off. Ingen ny native-build, ingen ny CI, inga fysiska installationer. iOS-paketet är en generator, inte en signerad IPA. Automatisk native-only-återgång är uppskjuten; behåll tidigare paket och säkerhetskopior för manuell återställning om något går fel. Manuell paketåterställning och iOS-migrering är ännu inte praktiskt verifierade.

Källor: https://github.com/ChiefBlade/rar-turbo/tree/7f390295cdc5d07582bc9987617321b9878d90d4 (native Windows/Android .6); https://github.com/ChiefBlade/rar-turbo/tree/4f9192df3a8b007b6fb1fb3fb3f2c467a208a487 (native iOS .8); https://github.com/ChiefBlade/rar-turbo/tree/3a69ded3357c3d246cf0f9cb9b7b7b6766b0d18f (Preindex 0.2.3). PACKAGE-REPORT.json har verifierade paket-/binärhashar.
