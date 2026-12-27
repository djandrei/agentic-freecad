// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <Base/CancelRequest.h>
#include <Base/Exception.h>
#include <Base/Sequencer.h>

namespace
{

/// Gives the tests the protected tryToCancel(), which the progress bar calls on Esc.
class TestSequencer: public Base::SequencerBase
{
public:
    using Base::SequencerBase::tryToCancel;
};

class SequencerTest: public ::testing::Test
{
protected:
    void TearDown() override
    {
        Base::CancelRequest::set(false);
    }

    TestSequencer sequencer;  // the last one created is the active one
};

}  // namespace

TEST_F(SequencerTest, endOfANestedOperationKeepsTheCancelState)
{
    Base::SequencerLauncher outer("outer", 10);
    sequencer.tryToCancel();
    {
        Base::SequencerLauncher inner("inner", 10);
        inner.stop();
    }
    EXPECT_TRUE(outer.wasCanceled());
}

TEST_F(SequencerTest, endOfTheOutermostOperationClearsTheCancelState)
{
    Base::SequencerLauncher outer("outer", 10);
    sequencer.tryToCancel();
    outer.stop();
    EXPECT_FALSE(sequencer.wasCanceled());
}

TEST_F(SequencerTest, cancelRequestOutlivesOperations)
{
    Base::CancelRequest::set(true);
    {
        Base::SequencerLauncher first("first", 10);
        EXPECT_TRUE(first.wasCanceled());
        EXPECT_THROW(first.next(true), Base::AbortException);
        EXPECT_NO_THROW(first.next(false));
    }
    Base::SequencerLauncher second("second", 10);
    EXPECT_TRUE(second.wasCanceled());
    Base::CancelRequest::set(false);
    EXPECT_FALSE(second.wasCanceled());
    EXPECT_NO_THROW(second.next(true));
}

TEST_F(SequencerTest, checkThrowsOnlyWhileRequested)
{
    EXPECT_NO_THROW(Base::CancelRequest::check());
    Base::CancelRequest::set(true);
    EXPECT_THROW(Base::CancelRequest::check(), Base::AbortException);
}
