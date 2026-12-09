package com.stellai.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** The app's languages (0.44): English by default, the phone's language when supported, the user's pick first. */
class I18nTest {
    @Test
    fun englishUnlessSomethingSaysOtherwise() {
        assertEquals("en", I18n.resolve("", "en"))
        assertEquals("en", I18n.resolve("", "ko"))        // not one of the seven: English
        assertEquals("es", I18n.resolve("", "es"))        // the phone's language
        assertEquals("de", I18n.resolve("de", "ja"))      // the user's pick wins
        assertEquals("en", I18n.resolve("en", "ja"))      // English chosen on a Japanese phone stays English
        assertEquals("ja", I18n.resolve("xx", "JA"))
    }

    @Test
    fun untranslatedTextStaysEnglish() {
        assertEquals("Settings", tr("Settings"))         // nothing loaded in a unit test
        assertTrue(I18n.SUPPORTED.keys.containsAll(listOf("en", "es", "fr", "de", "pt", "ja", "zh")))
    }

    @Test
    fun readsTheServersFiles() {
        val m = I18n.parse("""{"_language": "Español", "Settings": "Ajustes", "Empty": ""}""")
        assertEquals("Ajustes", m["Settings"])
        assertTrue("Empty" !in m)
    }
}
