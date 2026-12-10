package com.carddemo.batch.support;

import java.math.BigDecimal;
import java.math.BigInteger;
import java.math.RoundingMode;
import java.util.Locale;

/**
 * Codecs for COBOL DISPLAY numerics as they appear in the CardDemo ASCII data files.
 *
 * <p>Signed fields ({@code PIC S9(n)V99}) carry the sign as an overpunch on the last digit, using the
 * EBCDIC convention the data was exported with: {@code '{'}, {@code 'A'}-{@code 'I'} for +0..+9 and
 * {@code '}'}, {@code 'J'}-{@code 'R'} for -0..-9. Moves into a field truncate like COBOL without
 * {@code ROUNDED}: extra decimals and high-order digits are dropped.
 */
public final class Zoned {

    private static final String POSITIVE = "{ABCDEFGHI";
    private static final String NEGATIVE = "}JKLMNOPQR";
    private static final String ASCII_NEGATIVE = "pqrstuvwxy";

    private Zoned() {
    }

    public static BigDecimal parseSigned(String field, int scale) {
        String digits = field.strip();
        if (digits.isEmpty()) {
            return BigDecimal.ZERO.setScale(scale);
        }
        char last = digits.charAt(digits.length() - 1);
        boolean negative = false;
        int lastDigit;
        if (Character.isDigit(last)) {
            lastDigit = last - '0';
        } else if (POSITIVE.indexOf(last) >= 0) {
            lastDigit = POSITIVE.indexOf(last);
        } else if (NEGATIVE.indexOf(last) >= 0) {
            lastDigit = NEGATIVE.indexOf(last);
            negative = true;
        } else if (ASCII_NEGATIVE.indexOf(last) >= 0) {
            lastDigit = ASCII_NEGATIVE.indexOf(last);
            negative = true;
        } else {
            throw new NumberFormatException("Invalid zoned decimal: '" + field + "'");
        }
        BigInteger unscaled = new BigInteger(digits.substring(0, digits.length() - 1) + lastDigit);
        return new BigDecimal(negative ? unscaled.negate() : unscaled, scale);
    }

    /** Formats {@code value} as a {@code PIC S9(intDigits)V9(scale)} DISPLAY field. */
    public static String formatSigned(BigDecimal value, int intDigits, int scale) {
        BigInteger unscaled = fit(value, intDigits, scale).unscaledValue();
        String digits = String.format(Locale.ROOT, "%0" + (intDigits + scale) + "d", unscaled.abs());
        int lastDigit = digits.charAt(digits.length() - 1) - '0';
        char overpunch = unscaled.signum() < 0 ? NEGATIVE.charAt(lastDigit) : POSITIVE.charAt(lastDigit);
        return digits.substring(0, digits.length() - 1) + overpunch;
    }

    /** Truncates {@code value} to what a {@code PIC S9(intDigits)V9(scale)} field can hold. */
    public static BigDecimal fit(BigDecimal value, int intDigits, int scale) {
        BigInteger unscaled = value.setScale(scale, RoundingMode.DOWN).unscaledValue();
        BigInteger modulus = BigInteger.TEN.pow(intDigits + scale);
        BigInteger kept = unscaled.abs().mod(modulus);
        return new BigDecimal(unscaled.signum() < 0 ? kept.negate() : kept, scale);
    }

    /**
     * Formats an amount with the report edit pictures {@code -ZZZ,ZZZ,ZZZ.ZZ} ({@code signSymbol '-'})
     * and {@code +ZZZ,ZZZ,ZZZ.ZZ} ({@code signSymbol '+'}). A zero value prints as spaces.
     */
    public static String editAmount(BigDecimal value, char signSymbol) {
        BigDecimal amount = fit(value, 9, 2);
        if (amount.signum() == 0) {
            return " ".repeat(15);
        }
        String digits = String.format(Locale.ROOT, "%011d", amount.unscaledValue().abs());
        StringBuilder integerPart = new StringBuilder();
        boolean significant = false;
        for (int i = 0; i < 9; i++) {
            if (i > 0 && i % 3 == 0) {
                integerPart.append(significant ? ',' : ' ');
            }
            char digit = digits.charAt(i);
            significant |= digit != '0';
            integerPart.append(significant ? digit : ' ');
        }
        char sign;
        if (amount.signum() < 0) {
            sign = '-';
        } else {
            sign = signSymbol == '+' ? '+' : ' ';
        }
        return sign + integerPart.toString() + '.' + digits.substring(9);
    }
}
