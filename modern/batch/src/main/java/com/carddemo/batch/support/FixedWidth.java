package com.carddemo.batch.support;

import java.math.BigDecimal;

/** Field-by-field access to fixed-width records laid out by a COBOL copybook. */
public final class FixedWidth {

    private FixedWidth() {
    }

    /** Pads with spaces or truncates on the right, like a COBOL alphanumeric MOVE. */
    public static String pad(String value, int length) {
        if (value.length() >= length) {
            return value.substring(0, length);
        }
        return value + " ".repeat(length - value.length());
    }

    /** Reads consecutive fields from a record; short records are padded with spaces. */
    public static final class Reader {
        private final String record;
        private int position;

        public Reader(String record, int recordLength) {
            this.record = pad(record, recordLength);
        }

        public String text(int length) {
            String value = record.substring(position, position + length);
            position += length;
            return value;
        }

        public BigDecimal signed(int intDigits, int scale) {
            return Zoned.parseSigned(text(intDigits + scale), scale);
        }
    }

    /** Builds a record from consecutive fields. */
    public static final class Writer {
        private final StringBuilder record = new StringBuilder();

        public Writer text(String value, int length) {
            record.append(pad(value, length));
            return this;
        }

        public Writer signed(BigDecimal value, int intDigits, int scale) {
            record.append(Zoned.formatSigned(value, intDigits, scale));
            return this;
        }

        public String build(int recordLength) {
            if (record.length() != recordLength) {
                throw new IllegalStateException(
                        "Record built with " + record.length() + " bytes, expected " + recordLength);
            }
            return record.toString();
        }
    }
}
