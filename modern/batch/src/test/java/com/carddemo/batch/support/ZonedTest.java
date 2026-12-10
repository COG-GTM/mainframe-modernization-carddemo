package com.carddemo.batch.support;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.math.BigDecimal;
import org.junit.jupiter.api.Test;

class ZonedTest {

    @Test
    void parsesOverpunchedSigns() {
        assertEquals(new BigDecimal("504.77"), Zoned.parseSigned("0000005047G", 2));
        assertEquals(new BigDecimal("-91.22"), Zoned.parseSigned("0000000912K", 2));
        assertEquals(new BigDecimal("0.00"), Zoned.parseSigned("0000000000{", 2));
        assertEquals(new BigDecimal("-10.00"), Zoned.parseSigned("0000000100}", 2));
        assertEquals(new BigDecimal("15.00"), Zoned.parseSigned("001500", 2));
        assertEquals(new BigDecimal("-0.03"), Zoned.parseSigned("0000000000s", 2));
    }

    @Test
    void formatsWithEbcdicOverpunch() {
        assertEquals("0000005047G", Zoned.formatSigned(new BigDecimal("504.77"), 9, 2));
        assertEquals("0000000912K", Zoned.formatSigned(new BigDecimal("-91.22"), 9, 2));
        assertEquals("0000000000{", Zoned.formatSigned(BigDecimal.ZERO, 9, 2));
        assertEquals("00000001940{", Zoned.formatSigned(new BigDecimal("194.00"), 10, 2));
    }

    @Test
    void movesTruncateLikeCobol() {
        assertEquals(new BigDecimal("1.23"), Zoned.fit(new BigDecimal("1.2399"), 9, 2));
        assertEquals(new BigDecimal("-1.23"), Zoned.fit(new BigDecimal("-1.2399"), 9, 2));
        assertEquals(new BigDecimal("234.50"), Zoned.fit(new BigDecimal("1234.50"), 3, 2));
    }

    @Test
    void editsReportAmounts() {
        assertEquals("               ", Zoned.editAmount(BigDecimal.ZERO, '-'));
        assertEquals("               ", Zoned.editAmount(BigDecimal.ZERO, '+'));
        assertEquals("           .50", Zoned.editAmount(new BigDecimal("0.50"), '-').substring(1));
        assertEquals("            .05", Zoned.editAmount(new BigDecimal("0.05"), '-'));
        assertEquals("-        504.77", Zoned.editAmount(new BigDecimal("-504.77"), '-'));
        assertEquals("+      1,234.56", Zoned.editAmount(new BigDecimal("1234.56"), '+'));
        assertEquals("-123,456,789.01", Zoned.editAmount(new BigDecimal("-123456789.01"), '+'));
        assertEquals(" 100,000,000.00", Zoned.editAmount(new BigDecimal("100000000"), '-'));
    }
}
