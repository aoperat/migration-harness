using System;
using System.Collections.Generic;
using System.Configuration;
using System.Data;
using System.Linq;
using System.Web;
using System.Web.UI;
using System.Web.UI.HtmlControls;
using System.Web.UI.WebControls;

using APP.Common;
using APP.ServiceTalk;
using APP.WebUI;
using APP.COMM.BIZ;
using APP.COMM.BIZ.SAMPLE;

namespace APP.SAMPLE.LOAN.B
{
    public partial class LNB01S : WebFormBase
    {
        protected SampleCommon SampleCommon = new SampleCommon();

        protected void Page_Load(object sender, EventArgs e)
        {
            if (!IsPostBack)
            {
                this.InitControls();

                this.Retrieve(this.dpkFrLoanDt.SelectedDate.Replace(".", string.Empty) + "00", this.dpkToLoanDt.SelectedDate.Replace(".", string.Empty) + "24");
            }
        }

        #region 메소드
        private void InitControls()
        {
            string strToday = SampleCommon.CurrentDate;

            this.dpkFrLoanDt.SelectedDate = strToday.Substring(0, 7) + ".01";
            this.dpkToLoanDt.SelectedDate = strToday;
        }

        private void Retrieve(string fr_dtt, string to_dtt)
        {
            RequestPacket QP = new RequestPacket(TxType.NotSupported);
            QP.AddService("appdb1.샘플_도서관리_대출관리_대출내역_개인별조회");

            QP[0].SetParam("@fr_datt", fr_dtt);
            QP[0].SetParam("@to_datt", to_dtt);
            QP[0].SetParam("@sabeon", COMMCookies.APP_GaeinNo.ToString());

            using (ReturnPacket RP = ServiceBroker.Request(QP))
            {
                if (RP.Success)
                {
                    DataSet ds = (DataSet)RP[0]["Result"];
                    this.grdView.DataSource = ds;
                    this.grdView.DataBind();

                    COMMCommon.WebAccessibility(this.grdView, "도서대출내역조회 조회목록입니다.", "도서대출내역조회 목록(대출일자, 대출번호, 도서번호, 도서명(저자), 연체료, 신청서번호, 진행상태, 비고)");
                    COMMCommon.SearchCount(this.grdView, this.COM_Search_Count1);
                }
                else
                    CommonMessage.AlertMessage(this, RP.Message);
            }
        }
        #endregion

        #region 이벤트
        protected void btnSearch_Click(object sender, System.EventArgs e)
        {
            string strFrLoanDt = this.dpkFrLoanDt.SelectedDate;
            string strToLoanDt = this.dpkToLoanDt.SelectedDate;

            if (SampleCommon.CompareValues(ComparedType.Date, ref strFrLoanDt, ref strToLoanDt) > 0)
            {
                this.dpkFrLoanDt.SelectedDate = strFrLoanDt;
                this.dpkToLoanDt.SelectedDate = strToLoanDt;
            }

            this.Retrieve(this.dpkFrLoanDt.SelectedDate.Replace(".", string.Empty) + "00", this.dpkToLoanDt.SelectedDate.Replace(".", string.Empty) + "24");
        }
        #endregion

    }
}