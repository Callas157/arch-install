# A biblioteca da conexão encontra estas classes pelo nome.
-keep class com.sun.jna.** { *; }
-keep class computer.iroh.** { *; }
-keep class io.github.callas157.remoto.Recibo { <init>(); }
-keepattributes *Annotation*,Signature,InnerClasses,EnclosingMethod
-dontwarn **
-dontobfuscate
