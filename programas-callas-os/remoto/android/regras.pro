# A biblioteca da conexão encontra estas classes pelo nome.
-keep class com.sun.jna.** { *; }
-keep class computer.iroh.** { *; }
-keepattributes *Annotation*,Signature,InnerClasses,EnclosingMethod
-dontwarn **
-dontobfuscate
